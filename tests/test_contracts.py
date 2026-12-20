from pathlib import Path

import pytest
import yaml

from framework.audit import assert_inventory
from framework.client import Buyer

CASES = yaml.safe_load((Path(__file__).parents[1] / "data/cases.yaml").read_text(encoding="utf8"))


def cases(group):
    return [pytest.param(*row[1:], id=row[0]) for row in CASES[group]]


@pytest.mark.parametrize("qty,status", cases("quantities"))
def test_quantity(buyer, item, qty, status):
    sku = item()
    buyer.put(sku, 2)
    body = buyer.put(sku, qty, status)
    if status != 200:
        assert body["error"] == ("out_of_stock" if status == 409 else "invalid_line")
    # 改量失败时必须保留原购物车，不只检查错误码。
    assert buyer.cart() == [{"sku": sku, "quantity": qty if status == 200 else 2}]
    assert_inventory(buyer, sku, 3, 0)


@pytest.mark.parametrize("sku,status", cases("bad_skus"))
def test_unknown_or_invalid_sku(buyer, sku, status):
    result = buyer.put(sku, 1, status)
    assert result["error"] == ("unknown_sku" if status == 404 else "invalid_line")
    assert buyer.cart() == []


@pytest.mark.parametrize("stock,qty,price,expected", cases("orders"))
def test_purchase(buyer, item, stock, qty, price, expected):
    from uuid import uuid4

    sku = item(stock, price)
    buyer.put(sku, qty)
    _, order = buyer.buy(uuid4().hex)
    assert order["total"] == expected and order["currency"] == "CNY"
    assert order["state"] == "Placed"
    assert_inventory(buyer, sku, stock - qty, 1)
    assert buyer.cancel(order["number"])["state"] == "Cancelled"
    assert_inventory(buyer, sku, stock, 1)


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/products/abc"),
        ("GET", "/cart"),
        ("PUT", "/cart"),
        ("DELETE", "/cart"),
        ("POST", "/orders"),
        ("GET", "/orders/abc"),
        ("POST", "/orders/abc"),
    ],
)
def test_login_required(server, method, path):
    assert Buyer(server).call(method, path, 401)[1]["error"] == "login_required"


@pytest.mark.parametrize(
    "data,status",
    [
        ({}, 422),
        ({"username": "guest"}, 422),
        ({"username": "", "password": "abc"}, 422),
        ({"username": "missing", "password": "invalid"}, 401),
    ],
)
def test_login_contract(server, data, status):
    assert Buyer(server).call("POST", "/login", status, body=data)[1]["error"] == "credentials"


@pytest.mark.parametrize("key", ["", "a" * 49, "MixedCase", "a b", "abc_def"])
def test_bad_key(buyer, item, key):
    sku = item()
    buyer.put(sku)
    assert buyer.buy(key, 422)[1]["error"] == "checkout_key"
    assert_inventory(buyer, sku, 3, 0)


@pytest.mark.parametrize(
    "raw,content,status",
    [
        ("{", "application/json", 400),
        ("[]", "application/json", 422),
        ("null", "application/json", 422),
        ("{}", "text/plain", 415),
    ],
)
def test_payload(buyer, raw, content, status):
    buyer.call("PUT", "/cart", status, data=raw, headers={"Content-Type": content})
    assert buyer.cart() == []
