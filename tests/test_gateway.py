import httpx
from fastapi.testclient import TestClient

from gateway.main import create_app


def fake_service(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "method": request.method,
            "path": request.url.path,
            "user": request.headers.get("X-User-Id"),
            "body": request.content.decode(),
        },
    )


def broken_service(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("down")


def make_gateway(orders_handler, payments_handler) -> TestClient:
    orders = httpx.Client(base_url="http://orders", transport=httpx.MockTransport(orders_handler))
    payments = httpx.Client(
        base_url="http://payments", transport=httpx.MockTransport(payments_handler)
    )
    return TestClient(create_app(orders, payments))


def test_routes_go_to_right_service():
    gateway = make_gateway(fake_service, fake_service)
    user = {"X-User-Id": "alice"}

    answer = gateway.post("/orders", headers=user, json={"amount": 5, "description": "x"}).json()
    assert answer["path"] == "/orders"
    assert answer["user"] == "alice"
    assert '"amount":5' in answer["body"].replace(" ", "")

    assert gateway.get("/orders/42", headers=user).json()["path"] == "/orders/42"
    assert gateway.get("/orders", headers=user).json()["method"] == "GET"
    assert gateway.post("/accounts", headers=user).json()["path"] == "/accounts"
    assert gateway.get("/accounts/balance", headers=user).json()["path"] == "/accounts/balance"
    top_up = gateway.post("/accounts/top-up", headers=user, json={"amount": 10}).json()
    assert top_up["path"] == "/accounts/top-up"


def test_service_down_gives_503():
    gateway = make_gateway(broken_service, fake_service)
    user = {"X-User-Id": "alice"}

    response = gateway.get("/orders", headers=user)
    assert response.status_code == 503
    assert "заказов" in response.json()["detail"]
    assert gateway.get("/accounts/balance", headers=user).status_code == 200


def test_status_code_is_passed_through():
    def not_found(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "Счёт не найден"})

    gateway = make_gateway(fake_service, not_found)
    response = gateway.get("/accounts/balance", headers={"X-User-Id": "alice"})
    assert response.status_code == 404
    assert response.json() == {"detail": "Счёт не найден"}
