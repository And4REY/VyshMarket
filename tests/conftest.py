import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from orders.db import Database as OrdersDatabase
from orders.main import create_app as create_orders_app
from payments.db import Database as PaymentsDatabase
from payments.main import create_app as create_payments_app


def clean(dsn: str) -> None:
    with psycopg.connect(dsn) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")


@pytest.fixture
def payments_db() -> PaymentsDatabase:
    dsn = os.environ["PAYMENTS_TEST_DB"]
    clean(dsn)
    db = PaymentsDatabase(dsn)
    db.create_tables()
    return db


@pytest.fixture
def orders_db() -> OrdersDatabase:
    dsn = os.environ["ORDERS_TEST_DB"]
    clean(dsn)
    db = OrdersDatabase(dsn)
    db.create_tables()
    return db


@pytest.fixture
def payments(payments_db) -> TestClient:
    return TestClient(create_payments_app(payments_db))


@pytest.fixture
def orders(orders_db) -> TestClient:
    return TestClient(create_orders_app(orders_db))
