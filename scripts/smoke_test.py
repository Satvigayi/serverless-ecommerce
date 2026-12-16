"""Check a deployed stack and run one shopping flow against its real DynamoDB tables.

Local:  moto_server -p 5000  ->  terraform apply -var-file=local.tfvars  ->  python scripts/smoke_test.py
It reads the Terraform outputs, checks every resource exists, creates a Cognito admin + customer,
then calls the Lambda handler code with API Gateway-style events (Moto cannot run the JWT authorizer,
so the user's Cognito `sub` is passed the way the authorizer would pass it).
"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TF = os.environ.get("TERRAFORM", "terraform")
ENDPOINT = os.environ.setdefault("AWS_ENDPOINT_URL", "http://localhost:5000")
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
sys.path.insert(0, str(ROOT / "src"))

import boto3

PROJECT = "shopease"
failures = []


def check(ok, label):
    print(("PASS  " if ok else "FAIL  ") + label)
    if not ok:
        failures.append(label)


def outputs():
    raw = subprocess.run([TF, "output", "-json"], cwd=ROOT / "infra", capture_output=True, text=True, check=True).stdout
    return {k: v["value"] for k, v in json.loads(raw).items()}


def call(fn, route, body=None, path=None, sub=None, groups=""):
    event = {
        "routeKey": route,
        "pathParameters": path or {},
        "requestContext": {},
        "body": json.dumps(body) if body is not None else None,
    }
    if sub:
        event["requestContext"]["authorizer"] = {"jwt": {"claims": {"sub": sub, "cognito:groups": groups}}}
    res = fn(event, None)
    return res["statusCode"], json.loads(res["body"])


def main():
    out = outputs()
    for key, env in (("products", "PRODUCTS_TABLE"), ("carts", "CARTS_TABLE"), ("orders", "ORDERS_TABLE")):
        os.environ[env] = out["tables"][key]

    print(f"== Infrastructure (endpoint {ENDPOINT})")
    tables = boto3.client("dynamodb").list_tables()["TableNames"]
    check(all(t in tables for t in out["tables"].values()), "3 DynamoDB tables exist")
    fns = [f["FunctionName"] for f in boto3.client("lambda").list_functions()["Functions"]]
    check(len([f for f in fns if f.startswith(PROJECT + "-")]) == 8, "8 Lambda functions exist")
    apis = boto3.client("apigatewayv2").get_apis()["Items"]
    api = next(a for a in apis if a["Name"] == f"{PROJECT}-api")
    routes = {r["RouteKey"]: r for r in boto3.client("apigatewayv2").get_routes(ApiId=api["ApiId"])["Items"]}
    check(len(routes) == 8, "8 API routes exist")
    check(routes["GET /products"]["AuthorizationType"] == "NONE", "product list is public")
    check(routes["POST /orders"]["AuthorizationType"] == "JWT", "placing an order needs a Cognito sign-in")
    alarms = boto3.client("cloudwatch").describe_alarms(AlarmNamePrefix=PROJECT)["MetricAlarms"]
    check(len(alarms) == 18, f"18 CloudWatch alarms exist (found {len(alarms)})")

    print("== Users (Cognito)")
    idp = boto3.client("cognito-idp")
    pool = out["user_pool_id"]
    subs = {}
    for name in ("admin@example.com", "customer@example.com"):
        try:
            idp.admin_create_user(UserPoolId=pool, Username=name, MessageAction="SUPPRESS")
        except idp.exceptions.UsernameExistsException:
            pass
        attrs = idp.admin_get_user(UserPoolId=pool, Username=name)["UserAttributes"]
        subs[name] = next(a["Value"] for a in attrs if a["Name"] == "sub")
    idp.admin_add_user_to_group(UserPoolId=pool, Username="admin@example.com", GroupName="admin")
    groups = idp.admin_list_groups_for_user(UserPoolId=pool, Username="admin@example.com")["Groups"]
    check([g["GroupName"] for g in groups] == ["admin"], "admin user is in the admin group")
    admin, customer = subs["admin@example.com"], subs["customer@example.com"]

    print("== Shopping flow")
    import cart
    import orders
    import products

    s, p = call(
        products.create_product,
        "POST /products",
        {"name": "Wireless Mouse", "price_cents": 79900, "stock": 3},
        sub=admin,
        groups="[admin]",
    )
    check(s == 201, "admin adds a product")
    check(
        call(products.create_product, "POST /products", {"name": "X", "price_cents": 1}, sub=customer)[0] == 403,
        "customer cannot add products",
    )
    s, body = call(products.list_products, "GET /products")
    check(s == 200 and any(x["productId"] == p["productId"] for x in body["products"]), "product appears in the list")
    check(
        call(cart.add_to_cart, "POST /cart", {"productId": p["productId"], "quantity": 2}, sub=customer)[0] == 200,
        "customer adds 2 to cart",
    )
    s, order = call(orders.place_order, "POST /orders", {}, sub=customer)
    check(
        s == 201 and order["total_cents"] == 159800, f"order placed, total Rs {order.get('total_cents', 0) / 100:.2f}"
    )
    s, prod = call(products.get_product, "GET /products/{id}", path={"id": p["productId"]})
    check(prod["stock"] == 1, "stock went down from 3 to 1")
    call(cart.add_to_cart, "POST /cart", {"productId": p["productId"], "quantity": 5}, sub=customer)
    check(call(orders.place_order, "POST /orders", {}, sub=customer)[0] == 409, "ordering more than stock is refused")

    print(f"\n{'ALL PASSED' if not failures else str(len(failures)) + ' FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
