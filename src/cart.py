"""Shopping cart of the signed-in user: view, add, remove."""

from boto3.dynamodb.conditions import Key

from common import ApiError, body, handler, path_param, positive_int, table, user_id

MAX_QUANTITY = 99


@handler
def get_cart(event):
    uid = user_id(event)
    items = table("CARTS_TABLE").query(KeyConditionExpression=Key("userId").eq(uid))["Items"]
    return 200, {"items": items}


@handler
def add_to_cart(event):
    uid = user_id(event)
    data = body(event)
    product_id = str(data.get("productId", "")).strip()
    if not product_id:
        raise ApiError(400, "productId is required")
    quantity = positive_int(data, "quantity", maximum=MAX_QUANTITY, default=1)
    if "Item" not in table("PRODUCTS_TABLE").get_item(Key={"productId": product_id}):
        raise ApiError(404, "product not found")
    result = table("CARTS_TABLE").update_item(
        Key={"userId": uid, "productId": product_id},
        UpdateExpression="ADD quantity :q",
        ExpressionAttributeValues={":q": quantity},
        ReturnValues="ALL_NEW",
    )
    return 200, result["Attributes"]


@handler
def remove_from_cart(event):
    uid = user_id(event)
    product_id = path_param(event, "productId")
    table("CARTS_TABLE").delete_item(Key={"userId": uid, "productId": product_id})
    return 200, {"removed": product_id}
