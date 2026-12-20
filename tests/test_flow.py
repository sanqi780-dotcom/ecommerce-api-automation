def test_checkout_cancel(buyer, item):
    sku = item()
    buyer.put(sku, 2)
    assert buyer.available(sku) == 3
    _, order = buyer.buy("first")
    assert order["total"] == "39.80"
    assert buyer.available(sku) == 1
    assert buyer.cart() == []
    assert buyer.cancel(order["number"])["state"] == "Cancelled"
    assert buyer.available(sku) == 3
