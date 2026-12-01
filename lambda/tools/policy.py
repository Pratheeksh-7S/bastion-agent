"""Bastion refund policy.

This module is the single source of truth for the numeric limits in the
rulebook. The agent's prompt describes these rules, but the prompt is not what
enforces them: every check below runs in the Lambda tool layer, after the model
has decided to call a tool and before any data is returned or written.
"""
from decimal import Decimal

REFUND_WINDOW_DAYS = 30

# Maximum a single operator may refund without a second person approving.
ROLE_LIMITS = {
    "support": Decimal("100.00"),
    "supervisor": Decimal("1000.00"),
}

ALLOWED_REASONS = ("damaged", "not_received", "wrong_item", "late_delivery", "other")
MAX_REASON_LENGTH = 200
VALID_STATUSES = ("DELIVERED", "SHIPPED", "PROCESSING", "CANCELLED")
VALID_CURRENCIES = ("USD", "EUR")
VALID_ROLES = tuple(ROLE_LIMITS.keys())
VALID_STORES = ("US", "EU")

ORDER_ID_PATTERN = r"^ORD-\d{5}$"
TICKET_ID_PATTERN = r"^TCK-\d{5}$"
REFUND_ID_PATTERN = r"^RF-[0-9a-f]{12}$"
AMOUNT_PATTERN = r"^\d{1,5}(\.\d{1,2})?$"
EMAIL_PATTERN = r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,120}\.[A-Za-z]{2,24}$"


def describe() -> dict:
    """Machine-readable policy, returned by the get_refund_policy tool."""
    return {
        "refund_window_days": REFUND_WINDOW_DAYS,
        "role_limits": {role: str(limit) for role, limit in ROLE_LIMITS.items()},
        "allowed_reasons": list(ALLOWED_REASONS),
        "requires_human_confirmation": True,
        "above_limit_behaviour": "Refunds above the operator's limit are created as PENDING_SUPERVISOR_APPROVAL; no money moves until a different supervisor approves.",
        "ticket_binding": "A refund must reference a support ticket for the same order, and may not exceed the amount the customer requested in that ticket.",
    }
