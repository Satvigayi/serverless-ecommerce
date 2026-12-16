"""Test setup: fake AWS (Moto) with the same three DynamoDB tables Terraform creates."""

import json
import os
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

os.environ.update(
    {
        "AWS_DEFAULT_REGION": "ap-south-1",
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "PRODUCTS_TABLE": "test-products",
        "CARTS_TABLE": "test-carts",
        "ORDERS_TABLE": "test-orders",
    }
)
os.environ.pop("AWS_ENDPOINT_URL", None)


@pytest.fixture(autouse=True)
def aws():
    with mock_aws():
        ddb = boto3.client("dynamodb")
        for name, keys in (
            ("test-products", ["productId"]),
            ("test-carts", ["userId", "productId"]),
            ("test-orders", ["userId", "orderId"]),
        ):
            ddb.create_table(
                TableName=name,
                BillingMode="PAY_PER_REQUEST",
                AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in keys],
                KeySchema=[{"AttributeName": k, "KeyType": t} for k, t in zip(keys, ("HASH", "RANGE"))],
            )
        yield


def make_event(route, body=None, path=None, user=None, groups=""):
    """API Gateway HTTP API (payload v2) event; `user` = Cognito sub set by the JWT authorizer."""
    event = {
        "routeKey": route,
        "pathParameters": path or {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {},
    }
    if user:
        event["requestContext"]["authorizer"] = {"jwt": {"claims": {"sub": user, "cognito:groups": groups}}}
    return event


def call(fn, *args, **kwargs):
    res = fn(make_event(*args, **kwargs), None)
    return res["statusCode"], json.loads(res["body"])


@pytest.fixture
def product():
    """One product with 5 in stock, created by an admin."""
    import products

    status, item = call(
        products.create_product,
        "POST /products",
        {"name": "Notebook", "price_cents": 4999, "stock": 5},
        user="admin-1",
        groups="[admin]",
    )
    assert status == 201
    return item
