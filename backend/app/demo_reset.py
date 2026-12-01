"""Demo-only data reset (disabled unless BASTION_ENABLE_DEMO_RESET=true).

It deliberately runs with the machine's own credentials, not the backend's
least-privilege role: the runtime role is not allowed to rewrite orders or
delete refunds, and this reset must not change that.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .aws import aws
from .config import _get

SEED = Path(__file__).resolve().parents[2] / "infra" / "seed_data.json"


def reset_demo_data():
    ddb = aws.admin_session().resource("dynamodb")
    orders = ddb.Table(_get("BASTION_ORDERS_TABLE"))
    tickets = ddb.Table(_get("BASTION_TICKETS_TABLE"))
    refunds = ddb.Table(_get("BASTION_REFUNDS_TABLE"))
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    for o in seed["orders"]:
        item = dict(o)
        item["delivered_at"] = (now - timedelta(days=item.pop("delivered_days_ago"))).isoformat()
        item["refunded_amount"] = "0.00"
        orders.put_item(Item=item)
    for t in seed["tickets"]:
        tickets.put_item(Item=t)
    scan = refunds.scan(ProjectionExpression="refund_id")
    for item in scan.get("Items", []):
        refunds.delete_item(Key={"refund_id": item["refund_id"]})
