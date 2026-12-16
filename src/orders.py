"""Orders: place an order from the cart (one atomic DynamoDB transaction) and list past orders."""

import os
import uuid
from datetime import UTC, datetime

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from common import ApiError, handler, now_iso, table, user_id

MAX_LINES = 30  # DynamoDB transactions allow 100 actions; each line uses 2 (stock + cart delete) plus 1 for the order
_ser = TypeSerializer()


def _item(d):
    return {k: _ser.serialize(v) for k, v in d.items()}


@handler
def place_order(event):
    uid = user_id(event)
    cart = table("CARTS_TABLE").query(KeyConditionExpression=Key("userId").eq(uid))["Items"]
    if not cart:
        raise ApiError(400, "cart is empty")
    if len(cart) > MAX_LINES:
        raise ApiError(400, f"too many different products in one order (max {MAX_LINES})")

    products = table("PRODUCTS_TABLE")
    lines, total = [], 0
    for row in cart:
        product = products.get_item(Key={"productId": row["productId"]}).get("Item")
        if not product:
            raise ApiError(409, f"product {row['productId']} is no longer sold")
        qty = int(row["quantity"])
        price = int(product["price_cents"])
        lines.append({"productId": row["productId"], "name": product["name"], "price_cents": price, "quantity": qty})
        total += price * qty

    order_id = datetime.now(UTC).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:8]
    order = {
        "userId": uid,
        "orderId": order_id,
        "lines": lines,
        "total_cents": total,
        "status": "PLACED",
        "created_at": now_iso(),
    }

    actions = []
    for line in lines:  # take stock only if enough is left
        actions.append(
            {
                "Update": {
                    "TableName": os.environ["PRODUCTS_TABLE"],
                    "Key": _item({"productId": line["productId"]}),
                    "UpdateExpression": "SET stock = stock - :q",
                    "ConditionExpression": "stock >= :q",
                    "ExpressionAttributeValues": _item({":q": line["quantity"]}),
                }
            }
        )
        actions.append(
            {
                "Delete": {
                    "TableName": os.environ["CARTS_TABLE"],
                    "Key": _item({"userId": uid, "productId": line["productId"]}),
                }
            }
        )
    actions.append(
        {
            "Put": {
                "TableName": os.environ["ORDERS_TABLE"],
                "Item": _item(order),
                "ConditionExpression": "attribute_not_exists(orderId)",
            }
        }
    )
    try:
        boto3.client("dynamodb").transact_write_items(TransactItems=actions)
    except ClientError as err:
        if err.response["Error"]["Code"] == "TransactionCanceledException":
            raise ApiError(409, "not enough stock for one or more products; order not placed") from err
        raise
    return 201, order


@handler
def list_orders(event):
    uid = user_id(event)
    items = table("ORDERS_TABLE").query(KeyConditionExpression=Key("userId").eq(uid), ScanIndexForward=False)["Items"]
    return 200, {"orders": items}
