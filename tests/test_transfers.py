import uuid
from xmlrpc import client


def test_transfer_moves_money(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    r = client.post("/transfers", json={
        "from_account_id": bank, "to_account_id": alice, "amount": 50000,
    })
    assert r.status_code == 200
    assert r.json()["to_balance_after"] == 50000
    assert r.json()["from_balance_after"] == -50000


def test_overdraft_is_rejected(client, make_account):
    alice = make_account("Alice")
    bob = make_account("Bob")
    r = client.post("/transfers", json={
        "from_account_id": alice, "to_account_id": bob, "amount": 100,
    })
    assert r.status_code == 409
    assert r.json()["detail"] == "Insufficient funds"
    assert client.get(f"/accounts/{alice}/balance").json()["balance_paise"] == 0
    assert client.get(f"/accounts/{bob}/balance").json()["balance_paise"] == 0


def test_same_account_is_rejected(client, make_account):
    alice = make_account("Alice")
    r = client.post("/transfers", json={
        "from_account_id": alice, "to_account_id": alice, "amount": 100,
    })
    assert r.status_code == 400


def test_string_amount_is_rejected(client, make_account):
    alice = make_account("Alice")
    bob = make_account("Bob")
    r = client.post("/transfers", json={
        "from_account_id": alice, "to_account_id": bob, "amount": "100",
    })
    assert r.status_code == 422

def test_same_key_replays_the_payment(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    body = {"from_account_id": bank, "to_account_id": alice, "amount": 50000}
    headers = {"Idempotency-Key": uuid.uuid4().hex}

    first = client.post("/transfers", json=body, headers=headers)
    second = client.post("/transfers", json=body, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["replayed"] is True
    assert second.json()["transaction_id"] == first.json()["transaction_id"]

    balance = client.get(f"/accounts/{alice}/balance").json()["balance_paise"]
    assert balance == 50000


def test_same_key_different_payment_is_rejected(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    headers = {"Idempotency-Key": uuid.uuid4().hex}

    first = client.post("/transfers", json={
        "from_account_id": bank, "to_account_id": alice, "amount": 50000,
    }, headers=headers)

    assert first.status_code == 200

    r = client.post("/transfers", json={
        "from_account_id": bank, "to_account_id": alice, "amount": 70000,
    }, headers=headers)

    assert r.status_code == 409