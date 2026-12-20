import uuid

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    user_id TEXT PRIMARY KEY,
    balance BIGINT NOT NULL DEFAULT 0 CHECK (balance >= 0)
);
CREATE TABLE IF NOT EXISTS payments (
    order_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    amount BIGINT NOT NULL,
    success BOOLEAN NOT NULL,
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS inbox (
    message_id TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS outbox (
    id BIGSERIAL PRIMARY KEY,
    message_id TEXT NOT NULL UNIQUE,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ
);
"""


class Database:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def create_tables(self) -> None:
        with self.connect() as conn:
            conn.execute(SCHEMA)

    def create_account(self, user_id: str) -> dict | None:
        with self.connect() as conn:
            return conn.execute(
                "INSERT INTO accounts (user_id) VALUES (%s) "
                "ON CONFLICT DO NOTHING RETURNING user_id, balance",
                (user_id,),
            ).fetchone()

    def top_up(self, user_id: str, amount: int) -> dict | None:
        with self.connect() as conn:
            return conn.execute(
                "UPDATE accounts SET balance = balance + %s WHERE user_id = %s "
                "RETURNING user_id, balance",
                (amount, user_id),
            ).fetchone()

    def get_account(self, user_id: str) -> dict | None:
        with self.connect() as conn:
            return conn.execute(
                "SELECT user_id, balance FROM accounts WHERE user_id = %s", (user_id,)
            ).fetchone()

    def save_to_inbox(self, message_id: str, payload: dict) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "INSERT INTO inbox (message_id, payload) VALUES (%s, %s) "
                "ON CONFLICT DO NOTHING RETURNING message_id",
                (message_id, Jsonb(payload)),
            ).fetchone()
        return row is not None

    def process_next_inbox(self) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT message_id, payload FROM inbox WHERE processed_at IS NULL "
                "ORDER BY received_at LIMIT 1 FOR UPDATE SKIP LOCKED"
            ).fetchone()
            if row is None:
                return False
            self.pay(conn, row["payload"])
            conn.execute(
                "UPDATE inbox SET processed_at = now() WHERE message_id = %s",
                (row["message_id"],),
            )
        return True

    def pay(self, conn: psycopg.Connection, request: dict) -> None:
        order_id = request["order_id"]
        user_id = request["user_id"]
        amount = request["amount"]

        paid = conn.execute("SELECT 1 FROM payments WHERE order_id = %s", (order_id,)).fetchone()
        if paid is not None:
            return

        account = conn.execute("SELECT 1 FROM accounts WHERE user_id = %s", (user_id,)).fetchone()
        if account is None:
            success = False
            reason = "Счёт не найден"
        else:
            debited = conn.execute(
                "UPDATE accounts SET balance = balance - %s "
                "WHERE user_id = %s AND balance >= %s RETURNING balance",
                (amount, user_id, amount),
            ).fetchone()
            success = debited is not None
            reason = "Оплачено" if success else "Недостаточно средств"

        conn.execute(
            "INSERT INTO payments (order_id, user_id, amount, success, reason) "
            "VALUES (%s, %s, %s, %s, %s)",
            (order_id, user_id, amount, success, reason),
        )
        result = {"order_id": order_id, "success": success, "reason": reason}
        conn.execute(
            "INSERT INTO outbox (message_id, payload) VALUES (%s, %s)",
            (str(uuid.uuid4()), Jsonb(result)),
        )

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
