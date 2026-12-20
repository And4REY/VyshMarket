import threading

USER = {"X-User-Id": "alice"}


def request(order_id: str, amount: int, user_id: str = "alice") -> dict:
    return {"order_id": order_id, "user_id": user_id, "amount": amount}


def test_create_account(payments):
    response = payments.post("/accounts", headers=USER)
    assert response.status_code == 201
    assert response.json() == {"user_id": "alice", "balance": 0}


def test_second_account_is_not_created(payments):
    payments.post("/accounts", headers=USER)
    response = payments.post("/accounts", headers=USER)
    assert response.status_code == 409


def test_top_up_and_balance(payments):
    payments.post("/accounts", headers=USER)
    payments.post("/accounts/top-up", headers=USER, json={"amount": 300})
    payments.post("/accounts/top-up", headers=USER, json={"amount": 200})
    response = payments.get("/accounts/balance", headers=USER)
    assert response.json() == {"user_id": "alice", "balance": 500}


def test_top_up_without_account(payments):
    response = payments.post("/accounts/top-up", headers=USER, json={"amount": 100})
    assert response.status_code == 404


def test_balance_without_account(payments):
    assert payments.get("/accounts/balance", headers=USER).status_code == 404


def test_bad_amount_and_missing_user(payments):
    payments.post("/accounts", headers=USER)
    assert payments.post("/accounts/top-up", headers=USER, json={"amount": 0}).status_code == 422
    assert payments.get("/accounts/balance").status_code == 422


def test_duplicate_message_is_saved_once(payments_db):
    assert payments_db.save_to_inbox("m1", request("o1", 100))
    assert not payments_db.save_to_inbox("m1", request("o1", 100))
    assert payments_db.process_next_inbox()
    assert not payments_db.process_next_inbox()


def test_payment_success(payments_db):
    payments_db.create_account("alice")
    payments_db.top_up("alice", 500)
    payments_db.save_to_inbox("m1", request("o1", 300))
    payments_db.process_next_inbox()

    assert payments_db.get_account("alice")["balance"] == 200
    messages = payments_db.unsent_messages()
    assert len(messages) == 1
    assert messages[0]["payload"] == {"order_id": "o1", "success": True, "reason": "Оплачено"}


def test_same_order_is_paid_once(payments_db):
    payments_db.create_account("alice")
    payments_db.top_up("alice", 500)
    payments_db.save_to_inbox("m1", request("o1", 100))
    payments_db.save_to_inbox("m1", request("o1", 100))
    payments_db.save_to_inbox("m2", request("o1", 100))
    while payments_db.process_next_inbox():
        pass

    assert payments_db.get_account("alice")["balance"] == 400
    assert len(payments_db.unsent_messages()) == 1


def test_not_enough_money(payments_db):
    payments_db.create_account("alice")
    payments_db.top_up("alice", 50)
    payments_db.save_to_inbox("m1", request("o1", 100))
    payments_db.process_next_inbox()

    assert payments_db.get_account("alice")["balance"] == 50
    payload = payments_db.unsent_messages()[0]["payload"]
    assert payload["success"] is False
    assert payload["reason"] == "Недостаточно средств"


def test_no_account(payments_db):
    payments_db.save_to_inbox("m1", request("o1", 100, user_id="bob"))
    payments_db.process_next_inbox()
    payload = payments_db.unsent_messages()[0]["payload"]
    assert payload["success"] is False
    assert payload["reason"] == "Счёт не найден"


def test_mark_sent(payments_db):
    payments_db.save_to_inbox("m1", request("o1", 100))
    payments_db.process_next_inbox()
    message = payments_db.unsent_messages()[0]
    payments_db.mark_sent(message["id"])
    assert payments_db.unsent_messages() == []


def test_parallel_top_ups(payments_db):
    payments_db.create_account("alice")

    def top_up_many():
        for _ in range(20):
            payments_db.top_up("alice", 10)

    threads = []
    for _ in range(10):
        threads.append(threading.Thread(target=top_up_many))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert payments_db.get_account("alice")["balance"] == 2000


def test_parallel_payments_do_not_go_below_zero(payments_db):
    payments_db.create_account("alice")
    payments_db.top_up("alice", 300)
    for number in range(10):
        payments_db.save_to_inbox(f"m{number}", request(f"o{number}", 100))

    def process_all():
        while payments_db.process_next_inbox():
            pass

    threads = []
    for _ in range(5):
        threads.append(threading.Thread(target=process_all))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    successes = 0
    for message in payments_db.unsent_messages():
        if message["payload"]["success"]:
            successes += 1
    assert successes == 3
    assert len(payments_db.unsent_messages()) == 10
    assert payments_db.get_account("alice")["balance"] == 0
