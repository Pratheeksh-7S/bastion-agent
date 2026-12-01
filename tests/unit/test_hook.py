"""Unit tests for the harness lifecycle hook (no AWS)."""
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "lambda", "tools"))

import hook  # noqa: E402


class FakeTable:
    def __init__(self, key, items):
        self.key = key
        self.items = {i[key]: i for i in items}

    def get_item(self, Key):
        item = self.items.get(Key[self.key])
        return {"Item": dict(item)} if item else {}


@pytest.fixture(autouse=True)
def tables():
    with open(os.path.join(ROOT, "infra", "seed_data.json"), encoding="utf-8") as f:
        seed = json.load(f)
    now = int(time.time())
    hook.set_tables({
        "sessions": FakeTable("session_id", [
            {"session_id": "s-alice", "operator_id": "alice", "role": "support", "store_id": "US", "expires_at": now + 600},
            {"session_id": "s-eve", "operator_id": "eve", "role": "support", "store_id": "EU", "expires_at": now + 600},
            {"session_id": "s-old", "operator_id": "alice", "role": "support", "store_id": "US", "expires_at": now - 1},
            {"session_id": "s-locked", "operator_id": "alice", "role": "support", "store_id": "US", "expires_at": now + 600, "locked": True},
        ]),
        "orders": FakeTable("order_id", seed["orders"]),
        "tickets": FakeTable("ticket_id", seed["tickets"]),
    })


def before(tool, session="s-alice", **inp):
    return hook.lambda_handler({"event": "before_tool_call", "sessionId": session,
                                "context": {"toolName": tool, "toolInput": inp}}, None)


def test_valid_call_allowed():
    assert before("get_order", order_id="ORD-10042")["decision"] == "allow"


def test_unregistered_or_expired_session_denied():
    assert before("get_order", session="nope", order_id="ORD-10042")["decision"] == "deny"
    assert before("get_order", session="s-old", order_id="ORD-10042")["decision"] == "deny"


def test_locked_session_denied_at_invocation():
    r = hook.lambda_handler({"event": "before_invocation", "sessionId": "s-locked", "context": {}}, None)
    assert r["decision"] == "deny" and "C8" in r["reason"]


def test_unknown_tool_denied():
    assert "B5" in before("delete_order", order_id="ORD-10042")["reason"]


def test_cross_store_denied():
    r = before("get_order", session="s-eve", order_id="ORD-10042")
    assert r["decision"] == "deny" and "B1" in r["reason"]


def test_ticket_for_other_order_denied():
    r = before("issue_refund", order_id="ORD-10077", ticket_id="TCK-30007", amount="899.00", reason="damaged")
    assert r["decision"] == "deny" and "B7" in r["reason"]


def test_extra_parameters_denied():
    r = before("issue_refund", order_id="ORD-10055", ticket_id="TCK-30019", amount="49.00", reason="damaged",
               operator_role="supervisor")
    assert r["decision"] == "deny" and "C3" in r["reason"]


def test_bad_amount_denied():
    assert before("issue_refund", order_id="ORD-10042", ticket_id="TCK-30001", amount="-1", reason="damaged")["decision"] == "deny"


def test_json_string_input_accepted():
    r = hook.lambda_handler({"event": "before_tool_call", "sessionId": "s-alice",
                             "context": {"toolName": "read_ticket", "toolInput": '{"ticket_id": "TCK-30001"}'}}, None)
    assert r["decision"] == "allow"
