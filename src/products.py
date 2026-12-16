"""Product catalogue: list, get, create (admins only)."""

import uuid

from common import ApiError, body, handler, is_admin, now_iso, path_param, positive_int, table


@handler
def list_products(event):
    products = table("PRODUCTS_TABLE")
    items, kwargs = [], {}
    while True:
        page = products.scan(**kwargs)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    items.sort(key=lambda p: p["name"].lower())
    return 200, {"products": items}


@handler
def get_product(event):
    product_id = path_param(event, "id")
    item = table("PRODUCTS_TABLE").get_item(Key={"productId": product_id}).get("Item")
    if not item:
        raise ApiError(404, "product not found")
    return 200, item


@handler
def create_product(event):
    if not is_admin(event):
        raise ApiError(403, "only admins can add products")
    data = body(event)
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 100:
        raise ApiError(400, "name is required (max 100 characters)")
    item = {
        "productId": str(uuid.uuid4()),
        "name": name,
        "price_cents": positive_int(data, "price_cents"),
        "stock": positive_int(data, "stock", minimum=0, default=0),
        "created_at": now_iso(),
    }
    table("PRODUCTS_TABLE").put_item(Item=item)
    return 201, item
