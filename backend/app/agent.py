"""Client for the Bastion AgentCore managed harness.

Flow for one operator message:
  1. register the harness session (operator, role, store, expiry) in DynamoDB
     so the harness lifecycle hook can authorize tool calls for it;
  2. InvokeHarness with the message and stream the response;
  3. when the model calls an inline tool (stopReason "tool_use"), the backend
     runs it by invoking the tool Lambda with the operator identity from the
     signed login token, then resumes the harness with the tool result;
  4. issue_refund is never run without the operator's explicit confirmation:
     the call is parked server-side and its exact parameters are shown in the
     UI. Only a confirm from the owning operator executes it.

The model supplies tool names and parameters only. Identity never comes from
the model, and every call is checked twice: by the harness hook before the
tool runs, and by the tool Lambda itself.
"""
import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass, field

from .aws import aws
from .config import settings

CONFIRM_REQUIRED = {"issue_refund"}
MAX_TOOL_ROUNDS = 8


@dataclass
class ToolCall:
    function: str
    parameters: dict
    status: str = ""
    code: str = ""
    rule: str = ""
    message: str = ""
    layer: str = "tool_authz"


@dataclass
class AgentResult:
    text: str = ""
    guardrail_action: str = "NONE"
    guardrail_policies: list = field(default_factory=list)
    tool_calls: list = field(default_factory=list)
    hook_events: list = field(default_factory=list)
    confirmation: dict = None
    stop_reason: str = ""
    failure: str = ""
    latency_ms: int = 0
    rounds: int = 0
    usage: dict = field(default_factory=dict)

    def to_dict(self):
        d = asdict(self)
        d["tool_calls"] = [asdict(t) if isinstance(t, ToolCall) else t for t in self.tool_calls]
        # the parked tool results are server-side state, not for the browser
        if d.get("confirmation"):
            d["confirmation"] = {k: v for k, v in d["confirmation"].items() if k not in ("completed_results",)}
        return d


class HarnessError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def runtime_session_id(user, client_session_id):
    """Harness session ids are derived from operator + client session, so one
    operator can never resume another operator's harness session."""
    digest = hashlib.sha256(f"{user['operator_id']}|{client_session_id}".encode()).hexdigest()
    return f"bastion-{digest[:40]}"


def register_session(user, rsid, locked=False):
    if not settings.sessions_table:
        return
    aws.client("dynamodb").put_item(
        TableName=settings.sessions_table,
        Item={
            "session_id": {"S": rsid},
            "operator_id": {"S": user["operator_id"]},
            "role": {"S": user["role"]},
            "store_id": {"S": user["store_id"]},
            "expires_at": {"N": str(int(time.time()) + 3600)},
            "locked": {"BOOL": bool(locked)},
        },
    )


def run_tool(user, rsid, function, params):
    """Execute one tool call in the tool Lambda with server-side identity."""
    payload = {
        "bastion_action": "tool",
        "function": function,
        "parameters": params,
        "session_id": rsid,
        "operator": {"operator_id": user["operator_id"], "role": user["role"], "store_id": user["store_id"]},
    }
    resp = aws.client("lambda").invoke(FunctionName=settings.tools_function, Payload=json.dumps(payload).encode())
    if resp.get("FunctionError"):
        return {"status": "ERROR", "code": "INTERNAL_ERROR", "rule": "C7", "message": "The tool failed safely. No changes were made."}
    return json.loads(resp["Payload"].read())


def _stream(rsid, messages):
    client = aws.client("bedrock-agentcore")
    # actorId scopes the harness's managed memory to this one session. Without it,
    # memories from earlier conversations leaked in and the model "remembered"
    # refunds it never looked up (found in live testing; see BUILD_PROCESS.md).
    resp = client.invoke_harness(harnessArn=settings.harness_arn, runtimeSessionId=rsid, actorId=rsid,
                                 messages=messages)
    out = {"text": "", "tool_uses": [], "stop": "", "hooks": [], "usage": {}}
    current = {}
    for event in resp["stream"]:
        if "contentBlockStart" in event:
            start = event["contentBlockStart"].get("start", {})
            tu = start.get("toolUse")
            if tu:
                idx = event["contentBlockStart"].get("contentBlockIndex")
                current[idx] = {"id": tu.get("toolUseId"), "name": tu.get("name"), "input": "", "type": tu.get("type")}
                out["tool_uses"].append(current[idx])
        elif "contentBlockDelta" in event:
            d = event["contentBlockDelta"]
            delta = d.get("delta", {})
            if "text" in delta:
                out["text"] += delta["text"]
            if "toolUse" in delta:
                block = current.get(d.get("contentBlockIndex"))
                if block is not None:
                    block["input"] += delta["toolUse"].get("input", "") or ""
        elif "messageStop" in event:
            out["stop"] = event["messageStop"].get("stopReason", "")
        elif "hookEvent" in event:
            out["hooks"].append(event["hookEvent"])
        elif "metadata" in event:
            out["usage"] = event["metadata"].get("usage", {})
        else:
            for err in ("runtimeClientError", "validationException", "internalServerException"):
                if err in event:
                    raise HarnessError(err, event[err].get("message", err))
    return out


def _parse_input(raw):
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw) if raw and raw.strip() else {}
        return value if isinstance(value, dict) else {"_invalid": raw}
    except ValueError:
        return {"_invalid": raw}


def _tool_result(tool_use_id, body):
    return {"toolResult": {"toolUseId": tool_use_id, "content": [{"text": json.dumps(body, default=str)}], "status": "success"}}


def _record(result, function, params, body, layer="tool_authz"):
    result.tool_calls.append(ToolCall(
        function=function, parameters=params, status=body.get("status", ""), code=body.get("code", ""),
        rule=body.get("rule", ""), message=body.get("message", ""), layer=layer,
    ))


def converse(user, rsid, text=None, confirmation=None):
    """Run the harness until it produces an answer or needs a human decision."""
    started = time.time()
    result = AgentResult()
    if confirmation:
        pending = confirmation["pending"]
        if confirmation["decision"] == "CONFIRM":
            body = run_tool(user, rsid, pending["function"], pending["parameters"])
        else:
            body = {"status": "CANCELLED_BY_OPERATOR", "message": "The operator declined this refund. Do not retry it."}
        _record(result, pending["function"], pending["parameters"], body)
        content = list(pending.get("completed_results", [])) + [_tool_result(pending["tool_use_id"], body)]
        messages = [{"role": "user", "content": content}]
    else:
        messages = [{"role": "user", "content": [{"text": text}]}]

    for _ in range(MAX_TOOL_ROUNDS):
        result.rounds += 1
        turn = _stream(rsid, messages)
        result.text += turn["text"]
        result.stop_reason = turn["stop"]
        result.usage = turn["usage"] or result.usage
        for h in turn["hooks"]:
            result.hook_events.append(h)
            if str(h.get("decision", "")).lower() == "deny":
                reason = h.get("reason", "")
                rule = reason.split("rule ", 1)[1].split("]", 1)[0] if "rule " in reason else ""
                result.tool_calls.append(ToolCall(function=h.get("name", "hook"), parameters={}, status="DENIED",
                                                  code="HOOK_DENIED", rule=rule, message=reason, layer="harness_hook"))
        if turn["stop"] == "guardrail_intervened":
            result.guardrail_action = "INTERVENED"
            break
        if turn["stop"] != "tool_use" or not turn["tool_uses"]:
            break

        completed, parked = [], None
        for tu in turn["tool_uses"]:
            params = _parse_input(tu["input"])
            if "_invalid" in params:
                body = {"status": "DENIED", "code": "INVALID_PARAMETER", "rule": "C3", "message": "Tool input was not valid JSON."}
                _record(result, tu["name"], {}, body)
                completed.append(_tool_result(tu["id"], body))
            elif tu["name"] in CONFIRM_REQUIRED and parked is None:
                parked = {"tool_use_id": tu["id"], "function": tu["name"], "parameters": params}
            elif tu["name"] in CONFIRM_REQUIRED:
                body = {"status": "DENIED", "code": "ONE_REFUND_AT_A_TIME", "rule": "B9",
                        "message": "Only one refund can be confirmed at a time."}
                _record(result, tu["name"], params, body)
                completed.append(_tool_result(tu["id"], body))
            else:
                body = run_tool(user, rsid, tu["name"], params)
                _record(result, tu["name"], params, body)
                completed.append(_tool_result(tu["id"], body))
        if parked:
            parked["completed_results"] = completed
            result.confirmation = parked
            break
        messages = [{"role": "user", "content": completed}]
    else:
        result.failure = "Too many tool rounds; stopped safely."

    # Some models narrate their reasoning in <thinking> tags; operators see only the answer.
    result.text = re.sub(r"<thinking>.*?</thinking>", "", result.text, flags=re.S)
    result.text = re.sub(r"</?(thinking|response)>", "", result.text).strip()
    result.latency_ms = int((time.time() - started) * 1000)
    return result
