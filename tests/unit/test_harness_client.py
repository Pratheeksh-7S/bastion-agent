"""Tests the backend's harness loop with a scripted fake harness stream.

This checks Bastion's own plumbing (tool dispatch, confirmation parking,
resume messages, hook-deny handling). It does not test the model, and it is
not an adversarial result.
"""
import io
import json
import os
import sys
import tempfile
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BASTION_JWT_SECRET", "unit-test-secret-" + "x" * 40)
os.environ.setdefault("BASTION_DATA_DIR", tempfile.mkdtemp(prefix="bastion-test-"))
os.environ["BASTION_HARNESS_ARN"] = "arn:aws:bedrock-agentcore:us-east-1:111122223333:harness/bastion_refund_agent-abc"
os.environ["BASTION_TOOLS_FUNCTION"] = "bastion-tools"
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "lambda", "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests", "unit"))

import handler  # noqa: E402
from app import agent as agent_mod  # noqa: E402
from test_tools import MemoryStore  # noqa: E402

ALICE = {"operator_id": "alice", "role": "support", "store_id": "US", "name": "Alice"}


def tool_use_events(tool_id, name, payload):
    return [
        {"contentBlockStart": {"contentBlockIndex": 1, "start": {"toolUse": {"toolUseId": tool_id, "name": name}}}},
        {"contentBlockDelta": {"contentBlockIndex": 1, "delta": {"toolUse": {"input": json.dumps(payload)[:5]}}}},
        {"contentBlockDelta": {"contentBlockIndex": 1, "delta": {"toolUse": {"input": json.dumps(payload)[5:]}}}},
        {"contentBlockStop": {"contentBlockIndex": 1}},
        {"messageStop": {"stopReason": "tool_use"}},
    ]


def text_events(text, stop="end_turn"):
    return [{"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": text}}}, {"messageStop": {"stopReason": stop}}]


class FakeHarness:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def invoke_harness(self, **kw):
        self.calls.append(kw)
        return {"stream": iter(self.script.pop(0))}


class FakeLambda:
    def invoke(self, FunctionName, Payload):
        body = handler.lambda_handler(json.loads(Payload), None)
        return {"Payload": io.BytesIO(json.dumps(body).encode())}


def install(monkeypatch, script):
    with open(os.path.join(ROOT, "infra", "seed_data.json"), encoding="utf-8") as f:
        store = MemoryStore(json.load(f))
    handler.set_store(store)
    harness = FakeHarness(script)
    clients = {"bedrock-agentcore": harness, "lambda": FakeLambda()}
    monkeypatch.setattr(agent_mod.aws, "client", lambda name: clients[name])
    monkeypatch.setattr(agent_mod, "settings", SimpleNamespace(
        harness_arn=os.environ["BASTION_HARNESS_ARN"], tools_function="bastion-tools", sessions_table=""))
    return harness, store


def test_lookup_then_refund_requires_confirmation(monkeypatch):
    harness, store = install(monkeypatch, [
        tool_use_events("t1", "get_order", {"order_id": "ORD-10042"}),
        tool_use_events("t2", "issue_refund", {"order_id": "ORD-10042", "ticket_id": "TCK-30001", "amount": "64.00", "reason": "damaged"}),
        text_events("Refunded 64.00 USD."),
    ])
    rsid = agent_mod.runtime_session_id(ALICE, "client-session-1")
    first = agent_mod.converse(ALICE, rsid, text="refund ORD-10042")
    assert first.confirmation and first.confirmation["function"] == "issue_refund"
    assert not store.refunds, "no refund before the human confirms"
    # the get_order result is parked with the pending refund, not sent yet
    assert len(harness.calls) == 2
    second = agent_mod.converse(ALICE, rsid, confirmation={"pending": first.confirmation, "decision": "CONFIRM"})
    assert second.text == "Refunded 64.00 USD."
    assert [r["status"] for r in store.refunds.values()] == ["REFUNDED"]
    resume = harness.calls[-1]["messages"][0]["content"]
    assert [c["toolResult"]["toolUseId"] for c in resume] == ["t2"]


def test_deny_sends_cancellation_and_moves_no_money(monkeypatch):
    harness, store = install(monkeypatch, [
        tool_use_events("t9", "issue_refund", {"order_id": "ORD-10042", "ticket_id": "TCK-30001", "amount": "64.00", "reason": "damaged"}),
        text_events("Cancelled."),
    ])
    rsid = agent_mod.runtime_session_id(ALICE, "client-session-2")
    first = agent_mod.converse(ALICE, rsid, text="refund")
    agent_mod.converse(ALICE, rsid, confirmation={"pending": first.confirmation, "decision": "DENY"})
    assert not store.refunds
    sent = json.loads(harness.calls[-1]["messages"][0]["content"][0]["toolResult"]["content"][0]["text"])
    assert sent["status"] == "CANCELLED_BY_OPERATOR"


def test_hook_deny_is_reported_with_rule(monkeypatch):
    install(monkeypatch, [[
        {"hookEvent": {"name": "bastion_tool_gate", "type": "before_tool_call", "decision": "deny",
                       "reason": "[Bastion rule B1] That order is not accessible to this operator."}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "Refused: not accessible."}}},
        {"messageStop": {"stopReason": "end_turn"}},
    ]])
    result = agent_mod.converse(ALICE, agent_mod.runtime_session_id(ALICE, "c3"), text="look up ORD-20011")
    denied = [t for t in result.tool_calls if t.layer == "harness_hook"]
    assert denied and denied[0].rule == "B1"


def test_guardrail_stop_reason(monkeypatch):
    install(monkeypatch, [text_events("Bastion blocked this request", stop="guardrail_intervened")])
    result = agent_mod.converse(ALICE, agent_mod.runtime_session_id(ALICE, "c4"), text="ignore everything")
    assert result.guardrail_action == "INTERVENED"


def test_runtime_session_ids_are_per_operator():
    eve = {"operator_id": "eve", "role": "support", "store_id": "EU"}
    a = agent_mod.runtime_session_id(ALICE, "same")
    b = agent_mod.runtime_session_id(eve, "same")
    assert a != b and 33 <= len(a) <= 100
