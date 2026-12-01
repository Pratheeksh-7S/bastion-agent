"""Load the synthetic demo data into DynamoDB.

    python scripts/seed.py            # upsert orders and tickets
    python scripts/seed.py --reset    # also clear the refunds ledger (test tables only)

Delivery dates are stored relative to "now", so the 30-day refund window
behaves the same whenever the demo is run.
"""
import argparse
import json
from datetime import datetime, timedelta, timezone

from common import ROOT, read_env, session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="delete all refund records and reset refunded totals")
    args = parser.parse_args()

    env = read_env()
    ddb = session().resource("dynamodb")
    orders = ddb.Table(env["BASTION_ORDERS_TABLE"])
    tickets = ddb.Table(env["BASTION_TICKETS_TABLE"])
    refunds = ddb.Table(env["BASTION_REFUNDS_TABLE"])
    seed = json.loads((ROOT / "infra" / "seed_data.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)

    for o in seed["orders"]:
        item = dict(o)
        item["delivered_at"] = (now - timedelta(days=item.pop("delivered_days_ago"))).isoformat()
        item["refunded_amount"] = "0.00"
        orders.put_item(Item=item)
    for t in seed["tickets"]:
        tickets.put_item(Item=t)
    print(f"seeded {len(seed['orders'])} orders and {len(seed['tickets'])} tickets")

    if args.reset:
        removed = 0
        scan = refunds.scan(ProjectionExpression="refund_id")
        while True:
            for item in scan.get("Items", []):
                refunds.delete_item(Key={"refund_id": item["refund_id"]})
                removed += 1
            if "LastEvaluatedKey" not in scan:
                break
            scan = refunds.scan(ProjectionExpression="refund_id", ExclusiveStartKey=scan["LastEvaluatedKey"])
        print(f"cleared {removed} refund records")


if __name__ == "__main__":
    main()
