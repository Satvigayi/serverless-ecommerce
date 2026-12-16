"""End-to-end tests of the Lambda handlers against Moto's fake DynamoDB."""

from conftest import call

import cart
import orders
import products


def test_admin_creates_and_anyone_lists_products(product):
    status, body = call(products.list_products, "GET /products")
    assert status == 200 and [p["name"] for p in body["products"]] == ["Notebook"]
    status, body = call(products.get_product, "GET /products/{id}", path={"id": product["productId"]})
    assert status == 200 and body["price_cents"] == 4999


def test_customer_cannot_create_product():
    status, _body = call(products.create_product, "POST /products", {"name": "X", "price_cents": 1}, user="u1")
    assert status == 403


def test_bad_product_input_is_rejected():
    for bad in (
        {"name": "", "price_cents": 10},
        {"name": "Pen", "price_cents": 0},
        {"name": "Pen", "price_cents": "10"},
        {"name": "Pen", "price_cents": 10, "stock": -1},
    ):
        status, _ = call(products.create_product, "POST /products", bad, user="a", groups="[admin]")
        assert status == 400, bad


def test_unknown_product_is_404():
    status, _ = call(products.get_product, "GET /products/{id}", path={"id": "nope"})
    assert status == 404


def test_cart_needs_sign_in():
    status, _ = call(cart.get_cart, "GET /cart")
    assert status == 401


def test_cart_add_twice_adds_quantity(product):
    pid = product["productId"]
    call(cart.add_to_cart, "POST /cart", {"productId": pid, "quantity": 2}, user="u1")
    status, row = call(cart.add_to_cart, "POST /cart", {"productId": pid, "quantity": 1}, user="u1")
    assert status == 200 and row["quantity"] == 3
    status, body = call(cart.get_cart, "GET /cart", user="u2")
    assert body["items"] == []  # other users don't see u1's cart


def test_cart_rejects_unknown_product_and_bad_quantity(product):
    assert call(cart.add_to_cart, "POST /cart", {"productId": "nope"}, user="u1")[0] == 404
    assert call(cart.add_to_cart, "POST /cart", {"productId": product["productId"], "quantity": 0}, user="u1")[0] == 400
    assert (
        call(cart.add_to_cart, "POST /cart", {"productId": product["productId"], "quantity": 100}, user="u1")[0] == 400
    )


def test_remove_from_cart(product):
    call(cart.add_to_cart, "POST /cart", {"productId": product["productId"]}, user="u1")
    call(cart.remove_from_cart, "DELETE /cart/{productId}", path={"productId": product["productId"]}, user="u1")
    assert call(cart.get_cart, "GET /cart", user="u1")[1]["items"] == []


def test_place_order_takes_stock_and_empties_cart(product):
    pid = product["productId"]
    call(cart.add_to_cart, "POST /cart", {"productId": pid, "quantity": 2}, user="u1")
    status, order = call(orders.place_order, "POST /orders", {}, user="u1")
    assert status == 201 and order["total_cents"] == 9998 and order["status"] == "PLACED"
    assert call(products.get_product, "GET /products/{id}", path={"id": pid})[1]["stock"] == 3
    assert call(cart.get_cart, "GET /cart", user="u1")[1]["items"] == []
    status, body = call(orders.list_orders, "GET /orders", user="u1")
    assert [o["orderId"] for o in body["orders"]] == [order["orderId"]]


def test_order_fails_whole_if_not_enough_stock(product):
    pid = product["productId"]
    call(cart.add_to_cart, "POST /cart", {"productId": pid, "quantity": 6}, user="u1")
    status, _body = call(orders.place_order, "POST /orders", {}, user="u1")
    assert status == 409
    assert call(products.get_product, "GET /products/{id}", path={"id": pid})[1]["stock"] == 5  # unchanged
    assert len(call(cart.get_cart, "GET /cart", user="u1")[1]["items"]) == 1  # cart kept
    assert call(orders.list_orders, "GET /orders", user="u1")[1]["orders"] == []


def test_empty_cart_cannot_order():
    assert call(orders.place_order, "POST /orders", {}, user="u1")[0] == 400


def test_bad_json_body_is_400():
    res = cart.add_to_cart(
        {
            "routeKey": "POST /cart",
            "body": "{not json",
            "requestContext": {"authorizer": {"jwt": {"claims": {"sub": "u1"}}}},
        },
        None,
    )
    assert res["statusCode"] == 400
