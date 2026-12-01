"""Shared helpers for the deploy, seed and teardown scripts.

Credentials always come from the standard AWS chain (AWS_PROFILE, SSO,
environment, instance role). Nothing here reads or writes access keys.
"""
import os
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / "backend" / ".env"


def session():
    region = os.environ.get("AWS_REGION") or read_env().get("AWS_REGION") or "ap-southeast-2"
    profile = os.environ.get("AWS_PROFILE") or read_env().get("AWS_PROFILE") or None
    return boto3.Session(profile_name=profile, region_name=region)


def read_env():
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip()
    return values


def write_env(updates):
    """Merge updates into backend/.env, keeping any values the user set."""
    values = read_env()
    values.update({k: v for k, v in updates.items() if v is not None})
    lines = ["# Generated/updated by scripts/deploy.py. Do not commit this file."]
    lines += [f"{k}={v}" for k, v in values.items()]
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
