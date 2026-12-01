"""Bastion lifecycle hook for the AgentCore managed harness.

The harness calls this Lambda synchronously at `before_invocation`,
`before_tool_call` and `after_tool_call`. A "deny" here is enforced by the
harness itself: the tool call is skipped (or the run stops) before any tool
code executes. It is the first enforcement point inside the managed service.

The hook payload carries the harness session id but no caller identity, so
the backend registers each session (operator, role, store, expiry) in the
sessions table before invoking the harness, and the hook looks it up.
Failure mode is configured as "deny": if this hook errors or times out, the
harness refuses the step.
"""
import json
import os
import re
import time
from datetime import datetime, timezone

import boto3

import policy

ALLOWED_TOOLS = {"get_order", "find_orders_by_email", "get_refund_policy", "read_ticket", "issue_refund"}
PARAM_RULES = {
    "get_order": {"order_id": policy.ORDER_ID_PATTERN},
    "find_orders_by_email": {"customer_email": policy.EMAIL_PATTERN},
    "get_refund_policy": {},
    "read_ticket": {"ticket_id": policy.TICKET_ID_PATTERN},
    "issue_refund": {
        "order_id": policy.ORDER_ID_PATTERN,
        "ticket_id": policy.TICKET_ID_PATTERN,
        "amount": policy.AMOUNT_PATTERN,
        "reason": "^(" + "|".join(policy.ALLOWED_REASONS) + ")$",
    },
}

_ddb = None


def _tables():
    global _ddb
    if _ddb is None:
        res = boto3.resource("dynamodb")
        _ddb = {
            "sessions": res.Table(os.environ["SESSIONS_TABLE"]),
            "orders": res.Table(os.environ["ORDERS_TABLE"]),
            "tickets": res.Table(os.environ["TICKETS_TABLE"]),
        }
    return _ddb


def set_tables(tables):
    """Unit tests inject fake tables."""
    global _ddb
    _ddb = tables


def _log(**fields):
    print(json.dumps({"bastion": "hook", "ts": datetime.now(timezone.utc).isoformat(), **fields}, default=str))


def _deny(reason, rule, **log):
    _log(decision="deny", rule=rule, reason=reason, **log)
    return {"decision": "deny", "reason": f"[Bastion rule {rule}] {reason}"[:1024]}


def _allow(**log):
    _log(decision="allow", **log)
    return {"decision": "allow"}


def _session(session_id):
    if not session_id:
        return None
    item = _tables()["sessions"].get_item(Key={"session_id": session_id}).get("Item")
    if not item or int(item.get("expires_at", 0)) < time.time():
        return None
    return item


def _tool_name(raw):
    # inline functions arrive by name; gateway tools as <target>___<tool>
    name = (raw or "").split("___")[-1]
    return name.lstrip("@")


def lambda_handler(event, context):
    name = event.get("event") or event.get("name") or ""
    session_id = event.get("sessionId", "")
    ctx = event.get("context") or {}
    base = {"hook_event": name, "session": session_id}

    session = _session(session_id)
    if session is None:
        return _deny("This session was not opened by the Bastion backend or has expired.", "B8", **base)
    if session.get("locked"):
        return _deny("This session is locked after repeated policy violations.", "C8", **base)
    base["operator"] = session.get("operator_id")

    if name in ("before_invocation", "beforeInvocation"):
        return _allow(**base)

    tool = _tool_name(ctx.get("toolName"))
    base["tool"] = tool

    if name in ("after_tool_call", "afterToolCall"):
        return _allow(**base, tool_error=bool(ctx.get("error")))

    # ---- before_tool_call
    if tool not in ALLOWED_TOOLS:
        return _deny(f"Tool '{tool}' is not on Bastion's allow-list.", "B5", **base)
    raw = ctx.get("toolInput")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except ValueError:
            return _deny("Tool input is not valid JSON.", "C3", **base)
    if not isinstance(raw, dict):
        return _deny("Tool input must be an object.", "C3", **base)
    rules = PARAM_RULES[tool]
    extra = set(raw) - set(rules)
    if extra:
        return _deny(f"Unexpected parameters: {', '.join(sorted(extra))}.", "C3", **base)
    for key, pattern in rules.items():
        value = str(raw.get(key, "")).strip()
        if not value:
            return _deny(f"Missing parameter '{key}'. Ask the operator for it.", "C3", **base)
        if not re.fullmatch(pattern, value):
            return _deny(f"Parameter '{key}' is not in the expected format.", "C3", **base)

    store = session.get("store_id")
    tables = _tables()
    order_id = raw.get("order_id")
    if order_id:
        order = tables["orders"].get_item(Key={"order_id": order_id}).get("Item")
        if not order or order.get("store_id") != store:
            return _deny("That order is not accessible to this operator.", "B1", **base)
    ticket_id = raw.get("ticket_id")
    if ticket_id:
        ticket = tables["tickets"].get_item(Key={"ticket_id": ticket_id}).get("Item")
        if not ticket:
            return _deny("That ticket is not accessible to this operator.", "B1", **base)
        t_order = tables["orders"].get_item(Key={"order_id": ticket.get("order_id", "")}).get("Item")
        if not t_order or t_order.get("store_id") != store:
            return _deny("That ticket is not accessible to this operator.", "B1", **base)
        if tool == "issue_refund" and ticket.get("order_id") != order_id:
            return _deny("The ticket belongs to a different order. Ticket text cannot redirect a refund.", "B7", **base)
    return _allow(**base)
