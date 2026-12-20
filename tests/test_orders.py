"""围绕同一订单生命周期验证重试、取消、购物车隔离和回滚。"""

from uuid import uuid4

import pytest

from framework.audit import assert_inventory


def test_empty_cart(buyer):
    assert buyer.buy(uuid4().hex, 409)[1]["error"] == "empty_cart"


def test_repeated_put_is_replace(buyer, item):
    sku = item()
    buyer.put(sku)
    buyer.put(sku)
    assert buyer.cart() == [{"sku": sku, "quantity": 1}]


def test_clear_is_idempotent(buyer, item):
    sku = item()
    buyer.put(sku)
    for _ in range(2):
        assert buyer.call("DELETE", "/cart", 200)[1] == {"items": []}
    assert_inventory(buyer, sku, 3, 0)


def test_cart_isolation(pair, item):
    a, b = pair
    sku = item()
    a.put(sku)
    assert not b.cart()
    b.put(sku, 3)
    assert a.cart() == [{"sku": sku, "quantity": 1}]


def test_replay_after_new_cart(buyer, item):
    old, new = item(), item()
    buyer.put(old)
    _, order = buyer.buy("old-key")
    buyer.put(new)
    assert buyer.buy("old-key", 200)[1] == order
    assert buyer.cart() == [{"sku": new, "quantity": 1}]
    assert_inventory(buyer, old, 2, 1)
    assert_inventory(buyer, new, 3, 0)


def test_same_key_different_buyers(pair, item):
    sku = item()
    orders = []
    for user in pair:
        user.put(sku)
        orders.append(user.buy("shared")[1]["number"])
    assert len(set(orders)) == 2
    assert_inventory(pair[0], sku, 1, 2)


def test_duplicate_cancel_does_not_release_other_order(pair, item):
    sku = item(2)
    for user in pair:
        user.put(sku)
        _, order = user.buy("last")
    for _ in range(2):
        assert pair[1].cancel(order["number"])["state"] == "Cancelled"
        assert_inventory(pair[0], sku, 1, 2)


def test_cancelled_key_cannot_buy_again(buyer, item):
    sku = item()
    buyer.put(sku)
    _, order = buyer.buy("voided")
    buyer.cancel(order["number"])
    assert buyer.buy("voided", 200)[1]["state"] == "Cancelled"
    assert_inventory(buyer, sku, 3, 1)


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_order_owner_only(pair, item, method):
    a, b = pair
    sku = item()
    a.put(sku)
    _, order = a.buy(uuid4().hex)
    path = "/orders/" + order["number"]
    b.call(method, path, 404, body={"action": "cancel"} if method == "POST" else None)
    assert a.call("GET", path, 200)[1] == order
    assert_inventory(a, sku, 2, 1)


def test_multiline_total_and_release(buyer, item):
    a, b = item(4, "0.25"), item(2, "3.40")
    buyer.put(a, 3)
    buyer.put(b, 2)
    _, order = buyer.buy("multi")
    assert order["total"] == "7.55"
    assert_inventory(buyer, a, 1, 1)
    assert_inventory(buyer, b, 0, 1)
    buyer.cancel(order["number"])
    assert_inventory(buyer, a, 4, 1)
    assert_inventory(buyer, b, 2, 1)


def test_failed_checkout_preserves_cart_and_key(pair, item):
    a, b = pair
    x, y = item(1), item(1)
    a.put(x)
    a.put(y)
    b.put(y)
    _, order = b.buy("take-y")
    assert a.buy("retry", 409)[1]["error"] == "out_of_stock"
    assert len(a.cart()) == 2
    assert_inventory(a, x, 1, 0)
    b.cancel(order["number"])
    a.buy("retry")
    assert_inventory(a, x, 0, 1)
    assert_inventory(a, y, 0, 2)


def test_roll_back_after_first_allocation(buyer, item, monkeypatch):
    # 仅在本地进程内将第二次分配替换为受控异常，检验已落库的第一行也会撤销。
    from oscar.apps.order.utils import OrderCreator

    from shop.views import Problem

    original = OrderCreator.update_stock_records
    calls = []

    def fail_second(self, line):
        calls.append(line.stockrecord_id)
        if len(calls) == 2:
            raise Problem(503, "simulated_failure")
        return original(self, line)

    a, b = item(), item()
    buyer.put(a)
    buyer.put(b)
    with monkeypatch.context() as m:
        m.setattr(OrderCreator, "update_stock_records", fail_second)
        assert buyer.buy("fault", 503)[1]["error"] == "simulated_failure"
    assert len(calls) == 2 and len(buyer.cart()) == 2
    for sku in (a, b):
        assert_inventory(buyer, sku, 3, 0)
    buyer.buy("fault")
    for sku in (a, b):
        assert_inventory(buyer, sku, 2, 1)
