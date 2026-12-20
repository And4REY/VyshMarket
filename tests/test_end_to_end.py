import os
import time
import uuid

import httpx
import pytest

GATEWAY_URL = os.environ.get("GATEWAY_URL")

pytestmark = pytest.mark.skipif(GATEWAY_URL is None, reason="нужна запущенная система")


def wait_for_status(client: httpx.Client, order_id: str) -> str:
    for _ in range(30):
        status = client.get(f"/orders/{order_id}").json()["status"]
        if status != "NEW":
            return status
        time.sleep(0.5)
    return "NEW"


def make_client() -> httpx.Client:
    user_id = "e2e-" + str(uuid.uuid4())
    return httpx.Client(base_url=GATEWAY_URL, headers={"X-User-Id": user_id}, timeout=10)


def test_paid_order_and_cancelled_order():
    client = make_client()
    assert client.post("/accounts").status_code == 201
    client.post("/accounts/top-up", json={"amount": 500})

    paid = client.post("/orders", json={"amount": 300, "description": "Кружка"}).json()
    assert paid["status"] == "NEW"
    assert wait_for_status(client, paid["id"]) == "FINISHED"

    too_big = client.post("/orders", json={"amount": 300, "description": "Ещё кружка"}).json()
    assert wait_for_status(client, too_big["id"]) == "CANCELLED"

    assert client.get("/accounts/balance").json()["balance"] == 200
    assert len(client.get("/orders").json()) == 2


def test_order_without_account_is_cancelled():
    client = make_client()
    order = client.post("/orders", json={"amount": 10, "description": "Значок"}).json()
    assert wait_for_status(client, order["id"]) == "CANCELLED"


def test_many_orders_at_once():
    client = make_client()
    client.post("/accounts")
    client.post("/accounts/top-up", json={"amount": 500})

    order_ids = []
    for number in range(10):
        order = client.post("/orders", json={"amount": 100, "description": f"Стикер {number}"})
        order_ids.append(order.json()["id"])

    finished = 0
    for order_id in order_ids:
        if wait_for_status(client, order_id) == "FINISHED":
            finished += 1

    assert finished == 5
    assert client.get("/accounts/balance").json()["balance"] == 0
