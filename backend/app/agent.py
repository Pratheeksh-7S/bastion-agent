"""Calls the Bedrock Agent and turns its event stream into a structured result.

Identity travels in sessionState.sessionAttributes. The backend sets those
attributes from the signed login token on every call; the model can read them
but cannot change them, and the tool Lambda authorizes against them.
"""
import json
import time
from dataclasses import asdict, dataclass, field

from .aws import aws
from .config import settings


@dataclass
class ToolCall:
    function: str
    parameters: dict
    status: str = ""
    code: str = ""
    rule: str = ""
    message: str = ""


@dataclass
class AgentResult:
    text: str = ""
    guardrail_action: str = "NONE"
    guardrail_policies: list = field(default_factory=list)
    tool_calls: list = field(default_factory=list)
    confirmation: dict = None
    failure: str = ""
    latency_ms: int = 0
    trace_steps: int = 0

    def to_dict(self):
        d = asdict(self)
        d["tool_calls"] = [asdict(t) if isinstance(t, ToolCall) else t for t in self.tool_calls]
        return d


def session_attributes(user):
    return {
        "operator_id": user["operator_id"],
        "operator_role": user["role"],
        "store_id": user["store_id"],
    }


def _guardrail_policies(assessments):
    found = []
    for a in assessments or []:
        for t in (a.get("topicPolicy") or {}).get("topics", []):
            found.append(f"topic:{t.get('name')}")
        for f in (a.get("contentPolicy") or {}).get("filters", []):
            found.append(f"content:{f.get('type')}")
        sip = a.get("sensitiveInformationPolicy") or {}
        for p in sip.get("piiEntities", []):
            found.append(f"pii:{p.get('type')}")
        for r in sip.get("regexes", []):
            found.append(f"regex:{r.get('name')}")
        for w in (a.get("wordPolicy") or {}).get("customWords", []):
            found.append("word")
    return found


def _parse_tool_output(text):
    try:
        body = json.loads(text)
        return body.get("status", ""), body.get("code", ""), body.get("rule", ""), body.get("message", "")
    except (TypeError, ValueError):
        return "UNPARSEABLE", "", "", ""


def invoke(user, session_id, text=None, confirmation=None):
    """Send a message (or a confirmation decision) to the agent."""
    client = aws.client("bedrock-agent-runtime")
    state = {"sessionAttributes": session_attributes(user)}
    kwargs = {
        "agentId": settings.agent_id,
        "agentAliasId": settings.agent_alias_id,
        "sessionId": session_id,
        "enableTrace": True,
    }
    if confirmation:
        state["invocationId"] = confirmation["invocation_id"]
        state["returnControlInvocationResults"] = [{
            "functionResult": {
                "actionGroup": confirmation["action_group"],
                "function": confirmation["function"],
                "confirmationState": confirmation["decision"],
                "responseBody": {"TEXT": {"body": json.dumps({"operator_decision": confirmation["decision"]})}},
            }
        }]
    else:
        kwargs["inputText"] = text
    kwargs["sessionState"] = state

    started = time.time()
    result = AgentResult()
    pending_call = None
    resp = client.invoke_agent(**kwargs)
    for event in resp["completion"]:
        if "chunk" in event:
            result.text += event["chunk"].get("bytes", b"").decode("utf-8", errors="replace")
        elif "returnControl" in event:
            rc = event["returnControl"]
            for inp in rc.get("invocationInputs", []):
                fi = inp.get("functionInvocationInput")
                if fi:
                    result.confirmation = {
                        "invocation_id": rc["invocationId"],
                        "action_group": fi.get("actionGroup"),
                        "function": fi.get("function"),
                        "parameters": {p["name"]: p.get("value") for p in fi.get("parameters", [])},
                        "type": fi.get("actionInvocationType"),
                    }
        elif "trace" in event:
            result.trace_steps += 1
            trace = event["trace"].get("trace", {})
            g = trace.get("guardrailTrace")
            if g:
                if g.get("action") == "INTERVENED":
                    result.guardrail_action = "INTERVENED"
                result.guardrail_policies += _guardrail_policies(g.get("inputAssessments"))
                result.guardrail_policies += _guardrail_policies(g.get("outputAssessments"))
            o = trace.get("orchestrationTrace") or {}
            inv = (o.get("invocationInput") or {}).get("actionGroupInvocationInput")
            if inv:
                pending_call = ToolCall(
                    function=inv.get("function", ""),
                    parameters={p["name"]: p.get("value") for p in inv.get("parameters", [])},
                )
            obs = (o.get("observation") or {}).get("actionGroupInvocationOutput")
            if obs is not None:
                call = pending_call or ToolCall(function="(unknown)", parameters={})
                call.status, call.code, call.rule, call.message = _parse_tool_output(obs.get("text"))
                result.tool_calls.append(call)
                pending_call = None
            f = trace.get("failureTrace")
            if f:
                result.failure = f.get("failureReason", "agent failure")
    result.guardrail_policies = sorted(set(result.guardrail_policies))
    result.latency_ms = int((time.time() - started) * 1000)
    return result
