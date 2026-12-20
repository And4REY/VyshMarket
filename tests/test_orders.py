USER = {"X-User-Id": "alice"}
ORDER = {"amount": 100, "description": "Худи ВШЭ"}


def test_create_order_writes_outbox(orders, orders_db):
    response = orders.post("/orders", headers=USER, json=ORDER)
    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "NEW"
    assert order["user_id"] == "alice"

    messages = orders_db.unsent_messages()
    assert len(messages) == 1
    assert messages[0]["payload"] == {"order_id": order["id"], "user_id": "alice", "amount": 100}


def test_list_only_own_orders(orders):
    orders.post("/orders", headers=USER, json=ORDER)
    orders.post("/orders", headers=USER, json=ORDER)
    orders.post("/orders", headers={"X-User-Id": "bob"}, json=ORDER)
    assert len(orders.get("/orders", headers=USER).json()) == 2


def test_get_order(orders):
    order = orders.post("/orders", headers=USER, json=ORDER).json()
    response = orders.get(f"/orders/{order['id']}", headers=USER)
    assert response.json()["id"] == order["id"]


def test_foreign_or_unknown_order(orders):
    order = orders.post("/orders", headers=USER, json=ORDER).json()
    assert orders.get(f"/orders/{order['id']}", headers={"X-User-Id": "bob"}).status_code == 404
    assert orders.get("/orders/nope", headers=USER).status_code == 404


def test_bad_order(orders):
    bad = {"amount": -5, "description": "x"}
    assert orders.post("/orders", headers=USER, json=bad).status_code == 422


def test_payment_success_finishes_order(orders, orders_db):
    order = orders.post("/orders", headers=USER, json=ORDER).json()
    assert orders_db.apply_payment_result(order["id"], True)
    assert orders.get(f"/orders/{order['id']}", headers=USER).json()["status"] == "FINISHED"


def test_payment_fail_cancels_order(orders, orders_db):
    order = orders.post("/orders", headers=USER, json=ORDER).json()
    orders_db.apply_payment_result(order["id"], False)
    assert orders.get(f"/orders/{order['id']}", headers=USER).json()["status"] == "CANCELLED"


def test_duplicate_result_changes_nothing(orders, orders_db):
    order = orders.post("/orders", headers=USER, json=ORDER).json()
    orders_db.apply_payment_result(order["id"], True)
    assert not orders_db.apply_payment_result(order["id"], True)
    assert not orders_db.apply_payment_result(order["id"], False)
    assert orders.get(f"/orders/{order['id']}", headers=USER).json()["status"] == "FINISHED"
