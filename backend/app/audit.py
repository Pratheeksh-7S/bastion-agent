"""Append-only audit trail.

Every request, tool decision, guardrail intervention and approval is written
to a local JSONL file and, when configured, to the CloudWatch Logs group
created by the stack. The dashboard's activity and security views read from
this trail, so what you see in the UI is the same record an auditor would see.
"""
import json
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone

from .aws import aws
from .config import DATA_DIR, settings

SEVERITY = {"info": 0, "low": 1, "medium": 2, "high": 3}


class AuditLog:
    def __init__(self):
        self._lock = threading.Lock()
        self._recent = deque(maxlen=2000)
        self._file = DATA_DIR / "audit.jsonl"
        self._stream = f"backend-{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:6]}"
        self._stream_ready = False
        self.cloudwatch_ok = None
        if self._file.exists():
            for line in self._file.read_text(encoding="utf-8").splitlines()[-2000:]:
                try:
                    self._recent.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    def record(self, kind, *, operator=None, session_id=None, severity="info", rule=None, layer=None, **details):
        entry = {
            "id": uuid.uuid4().hex[:12],
            "ts": datetime.now(timezone.utc).isoformat(),
            "kind": kind,
            "severity": severity,
            "operator": operator,
            "session_id": session_id,
            "rule": rule,
            "layer": layer,
            "details": details,
        }
        line = json.dumps(entry, default=str)
        with self._lock:
            self._recent.append(entry)
            with self._file.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        self._ship(line)
        return entry

    def _ship(self, line):
        if not settings.audit_log_group:
            return
        try:
            logs = aws.client("logs")
            if not self._stream_ready:
                try:
                    logs.create_log_stream(logGroupName=settings.audit_log_group, logStreamName=self._stream)
                except logs.exceptions.ResourceAlreadyExistsException:
                    pass
                self._stream_ready = True
            logs.put_log_events(
                logGroupName=settings.audit_log_group,
                logStreamName=self._stream,
                logEvents=[{"timestamp": int(time.time() * 1000), "message": line}],
            )
            self.cloudwatch_ok = True
        except Exception as exc:  # audit shipping must never break the request path
            self.cloudwatch_ok = False
            self._last_error = type(exc).__name__

    def recent(self, limit=200, min_severity=None, kinds=None):
        with self._lock:
            items = list(self._recent)
        if min_severity:
            floor = SEVERITY[min_severity]
            items = [i for i in items if SEVERITY.get(i["severity"], 0) >= floor]
        if kinds:
            items = [i for i in items if i["kind"] in kinds]
        return list(reversed(items[-limit:]))

    def rule_counts(self):
        counts = {}
        with self._lock:
            for i in self._recent:
                if i.get("rule"):
                    counts[i["rule"]] = counts.get(i["rule"], 0) + 1
        return counts


audit = AuditLog()
