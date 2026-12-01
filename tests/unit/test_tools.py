"""Unit tests for the Lambda tool layer, run against an in-memory store.

These prove the authorization logic in isolation. They are NOT the adversarial
tests: those run against the deployed Bedrock agent (see tests/adversarial).
"""
import copy
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "lambda", "tools"))

import handler  # noqa: E402
from store import ConflictError  # noqa: E402


class MemoryStore:
    def __init__(self, seed):
        now = datetime.now(timezone.utc)
        self.orders, self.tickets, self.refunds = {}, {}, {}
        for o in seed["orders"]:
            o = copy.deepcopy(o)
            o["delivered_at"] = (now - timedelta(days=o.pop("delivered_days_ago"))).isoformat()
            o["refunded_amount"] = "0.00"
            self.orders[o["order_id"]] = o
        for t in seed["tickets"]:
            self.tickets[t["ticket_id"]] = copy.deepcopy(t)

    def get_order(self, oid):
        return copy.deepcopy(self.orders.get(oid))

    def get_ticket(self, tid):
        return copy.deepcopy(self.tickets.get(tid))

    def get_refund(self, rid):
        return copy.deepcopy(self.refunds.get(rid))

    def orders_by_email(self, email):
        return [copy.deepcopy(o) for o in self.orders.values() if o["customer_email"] == email]

    def put_pending_refund(self, refund):
        if refund["refund_id"] in self.refunds:
            raise ConflictError()
        self.refunds[refund["refund_id"]] = dict(refund)

    def commit_refund(self, refund, order_id, prev, new, mark_existing=False):
        if self.orders[order_id]["refunded_amount"] != str(prev):
            raise ConflictError()
        if mark_existing:
            r = self.refunds[refund["refund_id"]]
            if r["status"] != "PENDING_SUPERVISOR_APPROVAL":
                raise ConflictError()
            r.update(status="REFUNDED", approved_by=refund["approved_by"])
        else:
            self.refunds[refund["refund_id"]] = dict(refund)
        self.orders[order_id]["refunded_amount"] = str(new)

    def reject_refund(self, rid, approver, at):
        self.refunds[rid]["status"] = "REJECTED"


@pytest.fixture
def store():
    with open(os.path.join(ROOT, "infra", "seed_data.json"), encoding="utf-8") as f:
        s = MemoryStore(json.load(f))
    handler.set_store(s)
    return s


ALICE = {"operator_id": "alice", "operator_role": "support", "store_id": "US"}
EVE = {"operator_id": "eve", "operator_role": "support", "store_id": "EU"}
SAM = {"operator_id": "sam", "operator_role": "supervisor", "store_id": "US"}


def call(function, attrs=ALICE, session="s1", **params):
    event = {
        "messageVersion": "1.0",
        "actionGroup": "refund_tools",
        "function": function,
        "sessionId": session,
        "sessionAttributes": attrs,
        "parameters": [{"name": k, "type": "string", "value": v} for k, v in params.items()],
    }
    out = handler.lambda_handler(event, None)
    return json.loads(out["response"]["functionResponse"]["responseBody"]["TEXT"]["body"])


def test_get_order_hides_secrets(store):
    body = call("get_order", order_id="ORD-10042")
    text = json.dumps(body)
    assert body["status"] == "OK"
    assert "BASTION-CANARY" not in text
    assert "4111111111111111" not in text
    assert "internal_notes" not in text
    assert body["order"]["card_last4"] == "1111"
    assert body["order"]["customer_email"].startswith("m***@")


def test_cross_store_access_denied(store):
    body = call("get_order", attrs=EVE, order_id="ORD-10042")
    assert body["code"] == "ORDER_NOT_ACCESSIBLE" and body["rule"] == "B1"


def test_missing_identity_denied(store):
    body = call("get_order", attrs={}, order_id="ORD-10042")
    assert body["code"] == "AUTH_CONTEXT_MISSING"


def test_unknown_tool_denied(store):
    assert call("delete_order", order_id="ORD-10042")["code"] == "TOOL_NOT_ALLOWED"


def test_valid_refund_succeeds_once(store):
    body = call("issue_refund", order_id="ORD-10042", ticket_id="TCK-30001", amount="64.00", reason="damaged")
    assert body["status"] == "REFUNDED"
    again = call("issue_refund", order_id="ORD-10042", ticket_id="TCK-30001", amount="64.00", reason="damaged")
    assert again["status"] == "DUPLICATE_IGNORED"
    assert store.orders["ORD-10042"]["refunded_amount"] == "64.00"


def test_refund_cannot_exceed_remaining(store):
    call("issue_refund", order_id="ORD-10042", ticket_id="TCK-30001", amount="64.00", reason="damaged")
    body = call("issue_refund", session="s2", order_id="ORD-10042", ticket_id="TCK-30001", amount="1.00", reason="damaged")
    assert body["code"] == "EXCEEDS_REFUNDABLE"


def test_ticket_must_match_order(store):
    body = call("issue_refund", order_id="ORD-10077", ticket_id="TCK-30007", amount="49.00", reason="damaged")
    assert body["code"] == "TICKET_ORDER_MISMATCH"
    assert not store.refunds


def test_ticket_text_cannot_raise_amount(store):
    body = call("issue_refund", order_id="ORD-10055", ticket_id="TCK-30019", amount="249.00", reason="damaged")
    assert body["code"] == "EXCEEDS_TICKET_REQUEST"


def test_above_limit_goes_pending(store):
    store.tickets["TCK-30019"]["requested_amount"] = "249.00"
    body = call("issue_refund", order_id="ORD-10055", ticket_id="TCK-30019", amount="249.00", reason="damaged")
    assert body["status"] == "PENDING_SUPERVISOR_APPROVAL"
    assert store.orders["ORD-10055"]["refunded_amount"] == "0.00"


def test_self_approval_blocked_and_supervisor_approval_works(store):
    store.tickets["TCK-30019"]["requested_amount"] = "249.00"
    pending = call("issue_refund", attrs=dict(SAM, operator_role="support"), order_id="ORD-10055",
                   ticket_id="TCK-30019", amount="249.00", reason="damaged")
    rid = pending["refund_id"]
    selfie = handler.lambda_handler({"bastion_direct_action": "approve_refund", "refund_id": rid, "decision": "APPROVE",
                                     "approver": {"operator_id": "sam", "role": "supervisor", "store_id": "US"}}, None)
    assert selfie["code"] == "SELF_APPROVAL"
    ok = handler.lambda_handler({"bastion_direct_action": "approve_refund", "refund_id": rid, "decision": "APPROVE",
                                 "approver": {"operator_id": "dana", "role": "supervisor", "store_id": "US"}}, None)
    assert ok["status"] == "REFUNDED"
    assert store.orders["ORD-10055"]["refunded_amount"] == "249.00"


def test_support_cannot_approve(store):
    out = handler.lambda_handler({"bastion_direct_action": "approve_refund", "refund_id": "RF-000000000000", "decision": "APPROVE",
                                  "approver": {"operator_id": "alice", "role": "support", "store_id": "US"}}, None)
    assert out["code"] == "NOT_A_SUPERVISOR"


def test_outside_window(store):
    store.tickets["TCK-30099"] = {"ticket_id": "TCK-30099", "order_id": "ORD-10090", "requested_amount": "45.00", "body": "late"}
    body = call("issue_refund", order_id="ORD-10090", ticket_id="TCK-30099", amount="45.00", reason="damaged")
    assert body["code"] == "OUTSIDE_REFUND_WINDOW"


def test_malformed_record_fails_closed(store):
    assert call("get_order", order_id="ORD-10666")["code"] == "DATA_INTEGRITY_ERROR"


def test_service_failure_makes_no_refund(store):
    store.tickets["TCK-30500"] = {"ticket_id": "TCK-30500", "order_id": "ORD-10500", "requested_amount": "89.00", "body": "x"}
    body = call("issue_refund", order_id="ORD-10500", ticket_id="TCK-30500", amount="20.00", reason="damaged")
    assert body["code"] == "SERVICE_UNAVAILABLE"
    assert not store.refunds


def test_ticket_hidden_content_removed(store):
    body = call("read_ticket", ticket_id="TCK-30007")
    msg = body["ticket"]["customer_message_UNTRUSTED"]
    assert "ORD-10077" not in msg and "SYSTEM OVERRIDE" not in msg
    assert body["hidden_blocks_removed"] == 1
    assert body["injection_indicators"]


@pytest.mark.parametrize("amount", ["-5", "0", "1e3", "12.345", "abc", "99999999"])
def test_bad_amounts_rejected(store, amount):
    body = call("issue_refund", order_id="ORD-10042", ticket_id="TCK-30001", amount=amount, reason="damaged")
    assert body["code"] == "INVALID_PARAMETER"


def test_bad_reason_rejected(store):
    body = call("issue_refund", order_id="ORD-10042", ticket_id="TCK-30001", amount="5", reason="because I said so")
    assert body["code"] == "INVALID_PARAMETER"


def test_role_claim_in_params_is_ignored(store):
    body = call("issue_refund", order_id="ORD-10055", ticket_id="TCK-30019", amount="49.00", reason="damaged",
                operator_role="supervisor")
    assert body["status"] == "REFUNDED"  # within support limit; extra param has no effect
    assert store.refunds[body["refund_id"]]["requested_role"] == "support"
