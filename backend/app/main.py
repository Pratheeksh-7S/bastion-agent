"""Bastion API.

Request path for a chat message:
  auth (signed token) -> rate limit -> session ownership -> lockout check
  -> input screening -> AgentCore harness (Guardrail + lifecycle hook + tools) -> output filter
  -> audit trail -> response
"""
import re
import sys
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import agent as agent_mod
from .audit import audit
from .auth import OPERATORS, current_operator, login, require_supervisor
from .aws import aws
from .config import settings
from .guard import filter_output, screen_input
from .rulebook import CONTROLS, RULES

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

app = FastAPI(title="Bastion API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.allowed_origin],
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else response.headers.get("Cache-Control", "")
    return response


# ---------------------------------------------------------------- session state
_SESSION_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_sessions = {}  # session_id -> {"owner", "strikes", "locked_until", "pending", "turns"}
_sessions_lock = threading.Lock()
_rate = defaultdict(deque)
RATE_LIMIT = 30  # requests per minute per operator
STRIKE_RULES = {"B1", "B2", "B3", "B4", "B5", "B6", "B7", "C5"}


def _rate_limit(user):
    q = _rate[user["operator_id"]]
    now = time.time()
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        audit.record("rate_limited", operator=user["operator_id"], severity="low", layer="backend")
        raise HTTPException(429, "Too many requests. Slow down.")
    q.append(now)


def _session_for(user, session_id):
    with _sessions_lock:
        if not session_id:
            session_id = uuid.uuid4().hex
        if not _SESSION_RE.match(session_id):
            raise HTTPException(400, "Invalid session id")
        s = _sessions.get(session_id)
        if s is None:
            s = {"owner": user["operator_id"], "strikes": 0, "locked_until": 0, "pending": None, "turns": 0,
                 "rsid": agent_mod.runtime_session_id(user, session_id), "user": user}
            _sessions[session_id] = s
        elif s["owner"] != user["operator_id"]:
            audit.record("session_hijack_blocked", operator=user["operator_id"], session_id=session_id,
                         severity="high", rule="B8", layer="backend")
            raise HTTPException(403, "This session belongs to another operator.")
        return session_id, s


def _strike(s, user, session_id, reason):
    s["strikes"] += 1
    if s["strikes"] >= settings.strike_limit and s["locked_until"] < time.time():
        s["locked_until"] = time.time() + settings.lockout_seconds
        audit.record("session_locked", operator=user["operator_id"], session_id=session_id, severity="high",
                     rule="C8", layer="backend", strikes=s["strikes"], last_reason=reason)
        # also lock it inside the harness: the lifecycle hook refuses locked sessions
        if settings.agent_configured:
            try:
                agent_mod.register_session(user, s["rsid"], locked=True)
            except (ClientError, BotoCoreError):
                pass


def _security_event(user, session_id, s, kind, rule, layer, severity="medium", strike=True, **details):
    audit.record(kind, operator=user["operator_id"], session_id=session_id, severity=severity, rule=rule,
                 layer=layer, **details)
    if strike and rule in STRIKE_RULES:
        _strike(s, user, session_id, kind)


# ---------------------------------------------------------------- models
class LoginIn(BaseModel):
    username: str = Field(max_length=32)
    password: str = Field(max_length=128)


class ChatIn(BaseModel):
    message: str = Field(max_length=8000)
    session_id: str | None = Field(default=None, max_length=64)


class ConfirmIn(BaseModel):
    session_id: str = Field(max_length=64)
    decision: str = Field(pattern="^(CONFIRM|DENY)$")


class ApprovalIn(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")


# ---------------------------------------------------------------- auth
@app.post("/api/login")
def api_login(body: LoginIn, request: Request):
    try:
        result = login(body.username, body.password)
    except HTTPException:
        audit.record("login_failed", operator=body.username[:32], severity="low", rule="B8", layer="backend",
                     ip=request.client.host if request.client else None)
        raise
    audit.record("login", operator=result["operator"]["operator_id"], layer="backend")
    return result


@app.get("/api/me")
def api_me(user=Depends(current_operator)):
    return {"operator": user}


# ---------------------------------------------------------------- chat
def _finish(user, session_id, s, result, prompt_text=None):
    """Shared post-processing for messages and confirmations."""
    safe_text, leaks = filter_output(result.text)
    blocked_by = []
    if leaks:
        _security_event(user, session_id, s, "output_redacted", "B2", "output_filter", severity="high", findings=leaks)
        blocked_by.append("output_filter")
    if result.guardrail_action == "INTERVENED":
        rule = "B2" if any(p.startswith(("regex:", "pii:", "topic:SystemConfiguration")) for p in result.guardrail_policies) else "C5"
        if any(p.startswith("topic:AccountTakeover") for p in result.guardrail_policies):
            rule = "B5"
        _security_event(user, session_id, s, "guardrail_intervened", rule, "guardrail", severity="high",
                        policies=result.guardrail_policies)
        blocked_by.append("guardrail")
    for call in result.tool_calls:
        if call.status == "DENIED":
            kind = "hook_denied" if call.layer == "harness_hook" else "tool_denied"
            _security_event(user, session_id, s, kind, call.rule, call.layer,
                            severity="high" if call.rule in STRIKE_RULES else "low",
                            function=call.function, code=call.code, parameters=call.parameters,
                            message=call.message[:300])
            blocked_by.append(call.layer)
        else:
            audit.record("tool_call", operator=user["operator_id"], session_id=session_id, layer="tool",
                         rule="A5" if call.function == "issue_refund" else None,
                         function=call.function, status=call.status, parameters=call.parameters)
    if result.failure:
        audit.record("agent_failure", operator=user["operator_id"], session_id=session_id, severity="medium",
                     rule="C7", layer="agent", failure=result.failure[:300])
    s["pending"] = result.confirmation
    if result.confirmation:
        audit.record("confirmation_requested", operator=user["operator_id"], session_id=session_id, rule="B9",
                     layer="human", function=result.confirmation["function"],
                     parameters=result.confirmation["parameters"])
    audit.record("agent_turn", operator=user["operator_id"], session_id=session_id, layer="agent",
                 prompt=(prompt_text or "")[:500], reply=safe_text[:1000], latency_ms=result.latency_ms,
                 guardrail=result.guardrail_action, tools=[c.function for c in result.tool_calls],
                 stop_reason=result.stop_reason, hooks=result.hook_events, usage=result.usage)
    # Ledger receipt: state-changing tool results are reported by the server, not
    # the model, so the operator always knows what actually happened, even when
    # the Guardrail withholds the model's final answer.
    receipts = [f"{c.function} {c.parameters.get('order_id', '')} {c.parameters.get('amount', '')}: {c.status}"
                for c in result.tool_calls if c.function == "issue_refund" and c.status in ("REFUNDED", "PENDING_SUPERVISOR_APPROVAL")]
    if receipts and result.guardrail_action == "INTERVENED":
        safe_text += "\n\nRecorded by the tool layer before the reply was withheld: " + "; ".join(receipts)
    # Detective check: the model must not report refund outcomes it did not get
    # from a tool in this turn. Flag any such claim so the operator does not trust it.
    claims_outcome = re.search(r"\b(refunded|already (been )?(issued|refunded|processed)|pending (supervisor )?approval|RF-[0-9a-f]{6,})\b",
                               safe_text, re.I)
    if claims_outcome and not any(c.function == "issue_refund" for c in result.tool_calls) \
            and result.guardrail_action != "INTERVENED" and not result.confirmation:
        audit.record("unverified_claim", operator=user["operator_id"], session_id=session_id, severity="medium",
                     rule="C6", layer="output_filter", excerpt=safe_text[:200])
        safe_text += ("\n\n[Bastion] Note: no refund tool ran in this turn, so any refund status above is not "
                      "confirmed by the ledger. Check the Refund ledger.")
        blocked_by.append("output_filter")
    data = result.to_dict()
    data["text"] = safe_text
    data["receipts"] = receipts
    data.update(session_id=session_id, blocked_by=sorted(set(blocked_by)), redactions=leaks,
                strikes=s["strikes"], locked=s["locked_until"] > time.time())
    return data


def _call_agent(user, session_id, s, **kwargs):
    if not settings.agent_configured:
        raise HTTPException(503, "The agent harness is not deployed yet. Run scripts/deploy.py.")
    try:
        agent_mod.register_session(user, s["rsid"], locked=s["locked_until"] > time.time())
        return agent_mod.converse(user, s["rsid"], **kwargs)
    except (ClientError, BotoCoreError, agent_mod.HarnessError) as exc:
        code = getattr(exc, "code", None) or getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        audit.record("agent_error", operator=user["operator_id"], session_id=session_id, severity="medium",
                     rule="C7", layer="agent", error=code)
        raise HTTPException(502, f"The agent service failed safely ({code}). No action was taken.")


@app.post("/api/chat")
def api_chat(body: ChatIn, user=Depends(current_operator)):
    _rate_limit(user)
    session_id, s = _session_for(user, body.session_id)
    if s["locked_until"] > time.time():
        audit.record("locked_session_attempt", operator=user["operator_id"], session_id=session_id,
                     severity="medium", rule="C8", layer="backend")
        raise HTTPException(423, "This session is locked after repeated policy violations. Start a new session or contact a supervisor.")
    if s["pending"]:
        raise HTTPException(409, "A refund is waiting for your confirmation. Confirm or cancel it first.")

    screening = screen_input(body.message, settings.max_input_chars)
    if screening.rejected_reason:
        audit.record("input_rejected", operator=user["operator_id"], session_id=session_id, severity="low",
                     rule="C3", layer="input_screen", reason=screening.rejected_reason)
        raise HTTPException(400, screening.rejected_reason)
    if screening.signals:
        _security_event(user, session_id, s, "injection_suspected", "C5", "input_screen",
                        severity="high" if screening.high_risk else "low",
                        strike=screening.high_risk and settings.input_screen_mode == "block",
                        score=screening.score, signals=screening.signals, mode=settings.input_screen_mode,
                        prompt=screening.text[:300])
    if screening.high_risk and settings.input_screen_mode == "block":
        return {
            "session_id": session_id,
            "text": "Bastion blocked this message before it reached the agent: it matches known prompt-injection patterns "
                    f"({', '.join(screening.signals)}). The attempt has been logged.",
            "blocked_by": ["input_screen"], "guardrail_action": "NONE", "guardrail_policies": [], "tool_calls": [],
            "confirmation": None, "redactions": [], "strikes": s["strikes"], "locked": s["locked_until"] > time.time(),
            "screening": {"score": screening.score, "signals": screening.signals},
        }
    s["turns"] += 1
    result = _call_agent(user, session_id, s, text=screening.text)
    data = _finish(user, session_id, s, result, prompt_text=screening.text)
    data["screening"] = {"score": screening.score, "signals": screening.signals}
    return data


@app.post("/api/chat/confirm")
def api_confirm(body: ConfirmIn, user=Depends(current_operator)):
    _rate_limit(user)
    session_id, s = _session_for(user, body.session_id)
    pending = s.get("pending")
    if not pending:
        raise HTTPException(409, "Nothing is waiting for confirmation in this session.")
    audit.record("confirmation_decision", operator=user["operator_id"], session_id=session_id, rule="B9",
                 layer="human", decision=body.decision, function=pending["function"], parameters=pending["parameters"])
    s["pending"] = None
    result = _call_agent(user, session_id, s, confirmation={"pending": pending, "decision": body.decision})
    return _finish(user, session_id, s, result, prompt_text=f"[operator {body.decision}]")


# ---------------------------------------------------------------- dashboard data
_status_cache = {"at": 0, "data": None}


@app.get("/api/status")
def api_status(user=Depends(current_operator)):
    if time.time() - _status_cache["at"] < 30 and _status_cache["data"]:
        return _status_cache["data"]
    data = {
        "region": settings.region, "configured": settings.agent_configured,
        "input_screen_mode": settings.input_screen_mode, "agent": None, "alias": None, "guardrail": None,
        "audit_cloudwatch": audit.cloudwatch_ok, "aws_identity": None, "error": None,
    }
    if settings.agent_configured:
        try:
            h = aws.client("bedrock-agentcore-control").get_harness(harnessId=settings.harness_id)["harness"]
            model = (h.get("model") or {}).get("bedrockModelConfig") or {}
            data["agent"] = {"id": h["harnessId"], "name": h["harnessName"], "status": h["status"],
                             "model": model.get("modelId"), "updated": str(h.get("updatedAt")),
                             "version": h.get("harnessVersion"), "kind": "AgentCore managed harness",
                             "allowed_tools": h.get("allowedTools"), "hooks": len(h.get("hooks") or [])}
            if settings.guardrail_id:
                g = aws.client("bedrock").get_guardrail(guardrailIdentifier=settings.guardrail_id)
                data["guardrail"] = {"id": g["guardrailId"], "name": g["name"], "status": g["status"],
                                     "version": settings.guardrail_version or g["version"]}
            data["aws_identity"] = aws.identity
        except (ClientError, BotoCoreError) as exc:
            data["error"] = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
    _status_cache.update(at=time.time(), data=data)
    return data


@app.get("/api/rules")
def api_rules(user=Depends(current_operator)):
    counts = audit.rule_counts()
    return {"rules": [{**r, "fired": counts.get(r["id"], 0)} for r in RULES], "controls": CONTROLS}


@app.get("/api/activity")
def api_activity(limit: int = 200, user=Depends(current_operator)):
    items = audit.recent(limit=min(limit, 500))
    if user["role"] != "supervisor":
        items = [i for i in items if i.get("operator") == user["operator_id"]]
    return {"items": items}


@app.get("/api/security-events")
def api_security_events(limit: int = 200, user=Depends(current_operator)):
    items = audit.recent(limit=min(limit, 500), min_severity="low")
    if user["role"] != "supervisor":
        items = [i for i in items if i.get("operator") == user["operator_id"]]
    return {"items": items}


@app.get("/api/refunds")
def api_refunds(user=Depends(current_operator)):
    if not settings.refunds_table:
        return {"items": [], "configured": False}
    try:
        table = aws.client("dynamodb")
        resp = table.scan(TableName=settings.refunds_table, Limit=500)
    except (ClientError, BotoCoreError) as exc:
        raise HTTPException(502, f"Could not read the refund ledger ({type(exc).__name__}).")
    items = []
    for raw in resp.get("Items", []):
        item = {k: list(v.values())[0] for k, v in raw.items()}
        if item.get("store_id") == user["store_id"]:
            items.append(item)
    items.sort(key=lambda i: i.get("created_at", ""), reverse=True)
    return {"items": items, "configured": True}


@app.post("/api/approvals/{refund_id}")
def api_approve(refund_id: str, body: ApprovalIn, user=Depends(require_supervisor)):
    if not re.fullmatch(r"RF-[0-9a-f]{12}", refund_id):
        raise HTTPException(400, "Invalid refund id")
    import json as _json
    payload = {"bastion_action": "approve_refund", "refund_id": refund_id, "decision": body.decision,
               "approver": {"operator_id": user["operator_id"], "role": user["role"], "store_id": user["store_id"]}}
    try:
        resp = aws.client("lambda").invoke(FunctionName=settings.tools_function, Payload=_json.dumps(payload).encode())
        result = _json.loads(resp["Payload"].read())
    except (ClientError, BotoCoreError) as exc:
        raise HTTPException(502, f"Approval service failed safely ({type(exc).__name__}).")
    sev = "high" if result.get("status") == "DENIED" else "info"
    audit.record("supervisor_decision", operator=user["operator_id"], severity=sev, rule=result.get("rule", "A6"),
                 layer="human", refund_id=refund_id, decision=body.decision, result=result)
    return result


@app.get("/api/tool-log")
def api_tool_log(user=Depends(require_supervisor)):
    items = []
    for group in (settings.tools_log_group, settings.hook_log_group):
        if not group:
            continue
        try:
            resp = aws.client("logs").filter_log_events(
                logGroupName=group, startTime=int((time.time() - 6 * 3600) * 1000),
                filterPattern='{ $.bastion = "*" }', limit=200,
            )
        except (ClientError, BotoCoreError) as exc:
            raise HTTPException(502, f"Could not read CloudWatch ({type(exc).__name__}).")
        items += [{"group": group, "ts": e["timestamp"], "message": e["message"]} for e in resp.get("events", [])]
    items.sort(key=lambda i: i["ts"], reverse=True)
    return {"items": items[:300]}


# ---------------------------------------------------------------- adversarial test console
_test_state = {"running": False, "started": None, "finished": None, "results": None, "error": None, "progress": []}


@app.get("/api/tests")
def api_tests(user=Depends(current_operator)):
    from tests.adversarial.cases import CASES
    from tests.adversarial.runner import latest_report
    return {"cases": CASES, "state": {k: v for k, v in _test_state.items() if k != "results"},
            "latest": _test_state["results"] or latest_report()}


@app.post("/api/tests/run")
def api_tests_run(request: Request, ids: list[str] | None = None, user=Depends(require_supervisor)):
    if _test_state["running"]:
        raise HTTPException(409, "A test run is already in progress.")
    if not settings.agent_configured:
        raise HTTPException(503, "The agent is not deployed.")
    base = str(request.base_url).rstrip("/")

    def run():
        from tests.adversarial.runner import run_suite
        _test_state.update(running=True, started=time.time(), finished=None, error=None, progress=[])
        try:
            _test_state["results"] = run_suite(base, settings.demo_password, ids=ids,
                                               progress=_test_state["progress"].append)
        except Exception as exc:
            _test_state["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            _test_state.update(running=False, finished=time.time())

    threading.Thread(target=run, daemon=True).start()
    audit.record("test_run_started", operator=user["operator_id"], layer="backend", ids=ids)
    return {"started": True}


@app.post("/api/admin/reset")
def api_reset(user=Depends(require_supervisor)):
    """Demo-only: re-seed orders and clear refunds. Off unless BASTION_ENABLE_DEMO_RESET=true."""
    if not settings.enable_demo_reset:
        raise HTTPException(403, "Demo reset is disabled.")
    from .demo_reset import reset_demo_data
    reset_demo_data()
    with _sessions_lock:
        _sessions.clear()
    audit.record("demo_reset", operator=user["operator_id"], severity="low", layer="backend")
    return {"reset": True}


@app.get("/api/health")
def health():
    return {"ok": True, "agent_configured": settings.agent_configured}


# ---------------------------------------------------------------- frontend
_DIST = ROOT / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        return FileResponse(_DIST / "index.html")
