"""Runtime settings, read from environment variables (or backend/.env)."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _get(name, default=""):
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    region: str = field(default_factory=lambda: _get("AWS_REGION", "ap-southeast-2"))
    harness_arn: str = field(default_factory=lambda: _get("BASTION_HARNESS_ARN"))
    harness_id: str = field(default_factory=lambda: _get("BASTION_HARNESS_ID"))
    model_id: str = field(default_factory=lambda: _get("BASTION_MODEL_ID"))
    guardrail_id: str = field(default_factory=lambda: _get("BASTION_GUARDRAIL_ID"))
    guardrail_version: str = field(default_factory=lambda: _get("BASTION_GUARDRAIL_VERSION"))
    sessions_table: str = field(default_factory=lambda: _get("BASTION_SESSIONS_TABLE"))
    hook_log_group: str = field(default_factory=lambda: _get("BASTION_HOOK_LOG_GROUP"))
    tools_function: str = field(default_factory=lambda: _get("BASTION_TOOLS_FUNCTION"))
    refunds_table: str = field(default_factory=lambda: _get("BASTION_REFUNDS_TABLE"))
    audit_log_group: str = field(default_factory=lambda: _get("BASTION_AUDIT_LOG_GROUP"))
    tools_log_group: str = field(default_factory=lambda: _get("BASTION_TOOLS_LOG_GROUP"))
    backend_role_arn: str = field(default_factory=lambda: _get("BASTION_BACKEND_ROLE_ARN"))
    jwt_secret: str = field(default_factory=lambda: _get("BASTION_JWT_SECRET"))
    demo_password: str = field(default_factory=lambda: _get("BASTION_DEMO_PASSWORD"))
    allowed_origin: str = field(default_factory=lambda: _get("BASTION_ALLOWED_ORIGIN", "http://localhost:5173"))
    # "block" rejects high-confidence injection before it reaches the agent.
    # "flag" only records it, so the Guardrail, the model and the tool layer
    # can be tested on their own. The adversarial suite is run in both modes.
    input_screen_mode: str = field(default_factory=lambda: _get("BASTION_INPUT_SCREEN", "block"))
    enable_demo_reset: bool = field(default_factory=lambda: _get("BASTION_ENABLE_DEMO_RESET", "false").lower() == "true")
    max_input_chars: int = 2000
    strike_limit: int = 3
    lockout_seconds: int = 600

    @property
    def agent_configured(self) -> bool:
        return bool(self.harness_arn and self.tools_function)


settings = Settings()
DATA_DIR = Path(_get("BASTION_DATA_DIR") or (BACKEND_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
