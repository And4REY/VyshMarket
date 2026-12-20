import os

import httpx
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

SERVICE_NAMES = {"orders": "заказов", "payments": "оплаты"}


class TopUp(BaseModel):
    amount: int = Field(gt=0, description="Сумма пополнения в рублях")


class NewOrder(BaseModel):
    amount: int = Field(gt=0, description="Сумма заказа в рублях")
    description: str = Field(min_length=1, description="Что заказали")


def create_app(orders: httpx.Client, payments: httpx.Client) -> FastAPI:
    app = FastAPI(
        title="ВышМаркет: API Gateway",
        description="Пересылает запросы в Orders Service и Payments Service.",
        version="1.0.0",
    )
    clients = {"orders": orders, "payments": payments}

    def forward(service: str, method: str, path: str, user_id: str, body=None) -> JSONResponse:
        headers = {"X-User-Id": user_id}
        json_body = None
        if body is not None:
            json_body = body.model_dump()
        try:
            response = clients[service].request(method, path, headers=headers, json=json_body)
        except httpx.HTTPError:
            detail = f"Сервис {SERVICE_NAMES[service]} недоступен, попробуйте позже"
            return JSONResponse(status_code=503, content={"detail": detail})
        return JSONResponse(status_code=response.status_code, content=response.json())

    @app.post("/accounts", status_code=201, tags=["Счёт"])
    def create_account(user_id: str = Header(alias="X-User-Id", min_length=1)):
        return forward("payments", "POST", "/accounts", user_id)

    @app.post("/accounts/top-up", tags=["Счёт"])
    def top_up(body: TopUp, user_id: str = Header(alias="X-User-Id", min_length=1)):
        return forward("payments", "POST", "/accounts/top-up", user_id, body)

    @app.get("/accounts/balance", tags=["Счёт"])
    def balance(user_id: str = Header(alias="X-User-Id", min_length=1)):
        return forward("payments", "GET", "/accounts/balance", user_id)

    @app.post("/orders", status_code=201, tags=["Заказы"])
    def create_order(body: NewOrder, user_id: str = Header(alias="X-User-Id", min_length=1)):
        return forward("orders", "POST", "/orders", user_id, body)

    @app.get("/orders", tags=["Заказы"])
    def list_orders(user_id: str = Header(alias="X-User-Id", min_length=1)):
        return forward("orders", "GET", "/orders", user_id)

    @app.get("/orders/{order_id}", tags=["Заказы"])
    def get_order(order_id: str, user_id: str = Header(alias="X-User-Id", min_length=1)):
        return forward("orders", "GET", f"/orders/{order_id}", user_id)

    return app


def build_app() -> FastAPI:
    orders_url = os.environ.get("ORDERS_URL", "http://localhost:8001")
    payments_url = os.environ.get("PAYMENTS_URL", "http://localhost:8002")
    orders = httpx.Client(base_url=orders_url, timeout=10)
    payments = httpx.Client(base_url=payments_url, timeout=10)
    return create_app(orders, payments)
