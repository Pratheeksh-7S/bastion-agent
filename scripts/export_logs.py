"""Export recent Bastion decision logs from CloudWatch to docs/evidence/ as proof of enforcement.

    python scripts/export_logs.py [--hours 3]
"""
import argparse
import json
import time

from common import ROOT, read_env, session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=float, default=3)
    args = parser.parse_args()
    env = read_env()
    logs = session().client("logs")
    out = ROOT / "docs" / "evidence"
    out.mkdir(parents=True, exist_ok=True)
    start = int((time.time() - args.hours * 3600) * 1000)
    for key, name in (("BASTION_HOOK_LOG_GROUP", "cloudwatch-hook-decisions"),
                      ("BASTION_TOOLS_LOG_GROUP", "cloudwatch-tool-decisions"),
                      ("BASTION_AUDIT_LOG_GROUP", "cloudwatch-audit-trail")):
        group = env[key]
        lines, token = [], None
        while True:
            kw = {"logGroupName": group, "startTime": start, "filterPattern": "{ $.bastion = \"*\" || $.kind = \"*\" }"}
            if token:
                kw["nextToken"] = token
            resp = logs.filter_log_events(**kw)
            lines += [e["message"].strip() for e in resp.get("events", [])]
            token = resp.get("nextToken")
            if not token or len(lines) > 5000:
                break
        path = out / f"{name}.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        kinds = {}
        for line in lines:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            k = d.get("decision") or d.get("bastion") or d.get("kind")
            kinds[k] = kinds.get(k, 0) + 1
        print(f"{group}: {len(lines)} events -> {path.name} {kinds}")


if __name__ == "__main__":
    main()
