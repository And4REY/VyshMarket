import logging
import os
import threading

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from payments.db import Database
from payments.worker import run_worker


class TopUp(BaseModel):
    amount: int = Field(gt=0, description="Сумма пополнения в рублях")


def create_app(db: Database) -> FastAPI:
    app = FastAPI(title="ВышМаркет: Payments Service", version="1.0.0")

    @app.post("/accounts", status_code=201)
    def create_account(user_id: str = Header(alias="X-User-Id", min_length=1)) -> dict:
        account = db.create_account(user_id)
        if account is None:
            raise HTTPException(409, "Счёт у этого пользователя уже есть")
        return account

    @app.post("/accounts/top-up")
    def top_up(body: TopUp, user_id: str = Header(alias="X-User-Id", min_length=1)) -> dict:
        account = db.top_up(user_id, body.amount)
        if account is None:
            raise HTTPException(404, "Счёт не найден")
        return account

    @app.get("/accounts/balance")
    def balance(user_id: str = Header(alias="X-User-Id", min_length=1)) -> dict:
        account = db.get_account(user_id)
        if account is None:
            raise HTTPException(404, "Счёт не найден")
        return account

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
