import uuid

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    amount BIGINT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS outbox (
    id BIGSERIAL PRIMARY KEY,
    message_id TEXT NOT NULL UNIQUE,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ
);
"""

ORDER_FIELDS = "id, user_id, amount, description, status, created_at"


class Database:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def create_tables(self) -> None:
        with self.connect() as conn:
            conn.execute(SCHEMA)

    def create_order(self, user_id: str, amount: int, description: str) -> dict:
        order_id = str(uuid.uuid4())
        request = {"order_id": order_id, "user_id": user_id, "amount": amount}
        with self.connect() as conn:
            order = conn.execute(
                "INSERT INTO orders (id, user_id, amount, description, status) "
                f"VALUES (%s, %s, %s, %s, 'NEW') RETURNING {ORDER_FIELDS}",
                (order_id, user_id, amount, description),
            ).fetchone()
            conn.execute(
                "INSERT INTO outbox (message_id, payload) VALUES (%s, %s)",
                (str(uuid.uuid4()), Jsonb(request)),
            )
        return order

    def list_orders(self, user_id: str) -> list[dict]:
        with self.connect() as conn:
            return conn.execute(
                f"SELECT {ORDER_FIELDS} FROM orders WHERE user_id = %s ORDER BY created_at",
                (user_id,),
            ).fetchall()

    def get_order(self, user_id: str, order_id: str) -> dict | None:
        with self.connect() as conn:
            return conn.execute(
                f"SELECT {ORDER_FIELDS} FROM orders WHERE id = %s AND user_id = %s",
                (order_id, user_id),
            ).fetchone()

    def apply_payment_result(self, order_id: str, success: bool) -> bool:
        status = "FINISHED" if success else "CANCELLED"
        with self.connect() as conn:
            row = conn.execute(
                "UPDATE orders SET status = %s WHERE id = %s AND status = 'NEW' RETURNING id",
                (status, order_id),
            ).fetchone()
        return row is not None

    def unsent_messages(self, limit: int = 50) -> list[dict]:
        with self.connect() as conn:
            return conn.execute(
                "SELECT id, message_id, payload FROM outbox WHERE sent_at IS NULL "
                "ORDER BY id LIMIT %s",
                (limit,),
            ).fetchall()

    def mark_sent(self, outbox_id: int) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE outbox SET sent_at = now() WHERE id = %s", (outbox_id,))
