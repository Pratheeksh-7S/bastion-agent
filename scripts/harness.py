"""Create or update the Bastion AgentCore managed harness.

Called by deploy.py after the CloudFormation stack is up. The harness is
configuration, not code: model + guardrail, system prompt, five inline tools,
an allow-list that excludes every built-in tool, and three lifecycle hooks
that call the Bastion hook Lambda with failureMode=deny.
"""
import json
import time

from botocore.exceptions import ClientError

from common import ROOT

ALLOWED = ["@get_order", "@find_orders_by_email", "@get_refund_policy", "@read_ticket", "@issue_refund"]


def tool_definitions(wrap_schema=False):
    tools = json.loads((ROOT / "infra" / "harness_tools.json").read_text(encoding="utf-8"))
    out = []
    for t in tools:
        schema = {"json": t["inputSchema"]} if wrap_schema else t["inputSchema"]
        out.append({"type": "inline_function", "name": t["name"],
                    "config": {"inlineFunction": {"description": t["description"], "inputSchema": schema}}})
    return out


def harness_config(outputs, model_id, wrap_schema=False):
    hook = lambda name: {"name": name, "target": {"lambda": {  # noqa: E731
        "arn": outputs["HookFunctionArn"], "timeoutSeconds": 5, "failureMode": "deny"}}}
    return {
        "executionRoleArn": outputs["HarnessRoleArn"],
        "model": {"bedrockModelConfig": {
            "modelId": model_id,
            "maxTokens": 2048,
            "temperature": 0.0,
            "apiFormat": "converse_stream",
            "additionalParams": {"guardrailConfig": {
                "guardrailIdentifier": outputs["GuardrailArn"],
                "guardrailVersion": outputs["GuardrailVersion"],
                "trace": "enabled",
            }},
        }},
        "systemPrompt": [{"text": (ROOT / "infra" / "agent_instruction.txt").read_text(encoding="utf-8").strip()}],
        "tools": tool_definitions(wrap_schema),
        "allowedTools": ALLOWED,
        "hooks": [
            {"beforeInvocation": hook("bastion_session_gate")},
            {"beforeToolCall": hook("bastion_tool_gate")},
            {"afterToolCall": hook("bastion_tool_audit")},
        ],
        "maxIterations": 12,
        "maxTokens": 2048,
        "timeoutSeconds": 120,
    }


def _find(ctl, name):
    token = None
    while True:
        resp = ctl.list_harnesses(**({"nextToken": token} if token else {}))
        for h in resp.get("harnesses", []):
            if h.get("harnessName") == name:
                return h
        token = resp.get("nextToken")
        if not token:
            return None


def _wait_ready(ctl, harness_id):
    for _ in range(80):
        h = ctl.get_harness(harnessId=harness_id)
        h = h.get("harness", h)
        status = h.get("status")
        if status == "READY":
            return h
        if status and status.endswith("FAILED"):
            raise RuntimeError(f"harness {status}: {h.get('failureReason') or h}")
        time.sleep(5)
    raise TimeoutError("harness did not become READY")


def deploy_harness(sess, outputs, name, model_id):
    ctl = sess.client("bedrock-agentcore-control")
    existing = _find(ctl, name)
    for wrap in (False, True):
        cfg = harness_config(outputs, model_id, wrap_schema=wrap)
        try:
            if existing:
                hid = existing["harnessId"]
                ctl.update_harness(harnessId=hid, **cfg)
            else:
                resp = ctl.create_harness(harnessName=name, **cfg)
                hid = resp["harness"]["harnessId"]
            break
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ValidationException" and "inputSchema" in str(exc) and not wrap:
                print("retrying with wrapped inputSchema ...")
                continue
            raise
    h = _wait_ready(ctl, hid)
    arn = h.get("arn") or h.get("harnessArn")
    print(f"harness {name} READY: {arn}")
    return arn, hid
