"""屏障使请求在同一时刻出发。数据库中的终态决定是否通过。"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import allure
import pytest

from framework.audit import assert_inventory

pytestmark = pytest.mark.race


def race(*calls):
    gate = Barrier(len(calls), timeout=8)

    def invoke(call):
        gate.wait()
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(invoke, calls))


def test_last_unit(pair, item):
    rounds = int(os.getenv("SHOP_ROUNDS", "5"))
    assert 1 <= rounds <= 100
    results = []
    for i in range(rounds):
        sku = item(1)
        for buyer in pair:
            buyer.put(sku)

        def buy(user, key=f"last-{i}"):
            return user.buy(key, (201, 409))

        responses = race(*(lambda u=u: buy(u) for u in pair))
        codes = [r[0] for r in responses]
        assert sorted(codes) == [201, 409], responses
        winner = codes.index(201)
        assert responses[1 - winner][1]["error"] == "out_of_stock"
        assert pair[1 - winner].cart() == [{"sku": sku, "quantity": 1}]
        assert_inventory(pair[winner], sku, 0, 1)
        pair[winner].cancel(responses[winner][1]["number"])
        assert_inventory(pair[winner], sku, 1, 1)
        pair[1 - winner].call("DELETE", "/cart", 200)
        results.append(
            {"round": i + 1, "http": codes, "available_after_order": 0, "available_after_cancel": 1}
        )
    allure.attach(
        json.dumps(results, indent=2),
        name="逐轮库存核对",
        attachment_type=allure.attachment_type.JSON,
    )
    print(f"last-unit rounds={len(results)} verified={len(results)}")


def test_same_request_four_times(buyer, item):
    sku = item(4)
    buyer.put(sku)
    replies = race(*[lambda: buyer.buy("same", (200, 201)) for _ in range(4)])
    assert sorted(code for code, _ in replies) == [200, 200, 200, 201]
    assert len({r["number"] for _, r in replies}) == 1
    assert_inventory(buyer, sku, 3, 1)


def test_simultaneous_cancellation(buyer, item):
    sku = item()
    buyer.put(sku, 2)
    _, order = buyer.buy("both")
    replies = race(*[lambda: buyer.cancel(order["number"]) for _ in range(3)])
    assert all(r["state"] == "Cancelled" for r in replies)
    assert_inventory(buyer, sku, 3, 1)
