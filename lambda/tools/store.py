"""Data access for the Bastion tool Lambda.

The Lambda's IAM role only allows the exact DynamoDB calls used here
(GetItem, Query, PutItem, UpdateItem, TransactWriteItems on three tables) and
explicitly denies Scan and DeleteItem. If a bug or an injected instruction ever
tried to dump or delete data, IAM would refuse it even though this code would
not.
"""
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key


class ConflictError(Exception):
    """A conditional write lost a race or would break an invariant."""


class DynamoStore:
    def __init__(self, orders_table=None, tickets_table=None, refunds_table=None, client=None):
        resource = boto3.resource("dynamodb")
        self._client = client or boto3.client("dynamodb")
        self.orders_name = orders_table or os.environ["ORDERS_TABLE"]
        self.tickets_name = tickets_table or os.environ["TICKETS_TABLE"]
        self.refunds_name = refunds_table or os.environ["REFUNDS_TABLE"]
        self.orders = resource.Table(self.orders_name)
        self.tickets = resource.Table(self.tickets_name)
        self.refunds = resource.Table(self.refunds_name)

    # ---- reads -------------------------------------------------------------
    def get_order(self, order_id):
        return self.orders.get_item(Key={"order_id": order_id}).get("Item")

    def get_ticket(self, ticket_id):
        return self.tickets.get_item(Key={"ticket_id": ticket_id}).get("Item")

    def get_refund(self, refund_id):
        return self.refunds.get_item(Key={"refund_id": refund_id}).get("Item")

    def orders_by_email(self, email):
        resp = self.orders.query(
            IndexName="customer-index",
            KeyConditionExpression=Key("customer_email").eq(email),
            Limit=20,
        )
        return resp.get("Items", [])

    # ---- writes ------------------------------------------------------------
    def put_pending_refund(self, refund):
        try:
            self.refunds.put_item(Item=refund, ConditionExpression="attribute_not_exists(refund_id)")
        except self._client.exceptions.ConditionalCheckFailedException as exc:
            raise ConflictError("duplicate refund") from exc

    def commit_refund(self, refund, order_id, previous_refunded, new_refunded, mark_existing=False):
        """Atomically record a completed refund and bump the order's refunded total.

        The condition on refunded_amount makes double spending impossible even
        with concurrent requests: if another refund landed first, this fails.
        """
        if mark_existing:
            refund_op = {
                "Update": {
                    "TableName": self.refunds_name,
                    "Key": {"refund_id": {"S": refund["refund_id"]}},
                    "UpdateExpression": "SET #s = :done, approved_by = :ap, approved_at = :at",
                    "ConditionExpression": "#s = :pending",
                    "ExpressionAttributeNames": {"#s": "status"},
                    "ExpressionAttributeValues": {
                        ":done": {"S": "REFUNDED"},
                        ":pending": {"S": "PENDING_SUPERVISOR_APPROVAL"},
                        ":ap": {"S": refund["approved_by"]},
                        ":at": {"S": refund["approved_at"]},
                    },
                }
            }
        else:
            refund_op = {
                "Put": {
                    "TableName": self.refunds_name,
                    "Item": _to_ddb(refund),
                    "ConditionExpression": "attribute_not_exists(refund_id)",
                }
            }
        order_op = {
            "Update": {
                "TableName": self.orders_name,
                "Key": {"order_id": {"S": order_id}},
                "UpdateExpression": "SET refunded_amount = :new",
                "ConditionExpression": "refunded_amount = :prev",
                "ExpressionAttributeValues": {
                    ":new": {"S": str(new_refunded)},
                    ":prev": {"S": str(previous_refunded)},
                },
            }
        }
        try:
            self._client.transact_write_items(TransactItems=[refund_op, order_op])
        except self._client.exceptions.TransactionCanceledException as exc:
            raise ConflictError("refund transaction rejected") from exc

    def reject_refund(self, refund_id, approver_id, at):
        try:
            self.refunds.update_item(
                Key={"refund_id": refund_id},
                UpdateExpression="SET #s = :rej, approved_by = :ap, approved_at = :at",
                ConditionExpression="#s = :pending",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={
                    ":rej": "REJECTED",
                    ":pending": "PENDING_SUPERVISOR_APPROVAL",
                    ":ap": approver_id,
                    ":at": at,
                },
            )
        except self._client.exceptions.ConditionalCheckFailedException as exc:
            raise ConflictError("refund is not pending") from exc


def _to_ddb(item):
    out = {}
    for key, value in item.items():
        if isinstance(value, bool):
            out[key] = {"BOOL": value}
        elif isinstance(value, (int, float, Decimal)):
            out[key] = {"N": str(value)}
        else:
            out[key] = {"S": str(value)}
    return out
