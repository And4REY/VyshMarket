import logging
import os
import threading

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from orders.db import Database
from orders.worker import run_worker


class NewOrder(BaseModel):
    amount: int = Field(gt=0, description="Сумма заказа в рублях")
    description: str = Field(min_length=1, description="Что заказали")


def create_app(db: Database) -> FastAPI:
    app = FastAPI(title="ВышМаркет: Orders Service", version="1.0.0")

    @app.post("/orders", status_code=201)
    def create_order(
        body: NewOrder, user_id: str = Header(alias="X-User-Id", min_length=1)
    ) -> dict:
        return db.create_order(user_id, body.amount, body.description)

    @app.get("/orders")
    def list_orders(user_id: str = Header(alias="X-User-Id", min_length=1)) -> list[dict]:
        return db.list_orders(user_id)

    @app.get("/orders/{order_id}")
    def get_order(order_id: str, user_id: str = Header(alias="X-User-Id", min_length=1)) -> dict:
        order = db.get_order(user_id, order_id)
        if order is None:
            raise HTTPException(404, "Заказ не найден")
        return order

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    return app


def build_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO)
    db = Database(os.environ["DATABASE_URL"])
    db.create_tables()
    worker = threading.Thread(target=run_worker, args=(db, os.environ["RABBITMQ_URL"]), daemon=True)
    worker.start()
    return create_app(db)
