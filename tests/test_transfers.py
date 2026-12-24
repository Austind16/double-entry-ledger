import uuid


def test_transfer_moves_money(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    r = client.post("/transfers", json={
        "from_account_id": bank, "to_account_id": alice, "amount": 50000,
    })
    assert r.status_code == 200
    assert r.json()["to_balance_after"] == 50000
    assert r.json()["from_balance_after"] == -50000


def test_overdraft_is_rejected(client, make_account, balance_of):
    alice = make_account("Alice")
    bob = make_account("Bob")
    r = client.post("/transfers", json={
        "from_account_id": alice, "to_account_id": bob, "amount": 100,
    })
    assert r.status_code == 409
    assert r.json()["detail"] == "Insufficient funds"
    assert balance_of(alice) == 0
    assert balance_of(bob) == 0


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


def test_same_key_replays_the_payment(client, make_account, balance_of):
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

    balance = balance_of(alice)
    assert balance == 50000


def test_same_key_different_payment_is_rejected(client, make_account, pay, balance_of):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    headers = {"Idempotency-Key": uuid.uuid4().hex}

    first = pay(bank, alice, amount=50000, headers=headers)

    assert first.status_code == 200

    r = client.post("/transfers", json={
        "from_account_id": bank, "to_account_id": alice, "amount": 70000,
    }, headers=headers)

    assert r.status_code == 409
    assert balance_of(alice) == 50000
    assert r.json()["detail"] == "Idempotency key already used for a different payment"


def test_transfer_to_unknown_account_is_rejected_and_rolled_back(client, make_account, pay, balance_of):
    bank = make_account("Bank", is_system=True)

    r = pay(bank, 999999999)

    assert r.status_code == 404
    assert r.json()["detail"] == "Account 999999999 not found"
    assert balance_of(bank) == 0


def test_transfer_from_unknown_account_is_rejected_and_rolled_back(client, make_account, pay, balance_of):
    alice = make_account("Alice")

    r = pay(999999999, alice)

    assert r.status_code == 404
    assert r.json()["detail"] == "Account 999999999 not found"
    assert balance_of(alice) == 0


def test_zero_amount_is_rejected(client, make_account, pay):
    alice = make_account("Alice")
    bob = make_account("Bob")

    r = pay(alice, bob, amount=0)

    assert r.status_code == 422


def test_negative_amount_is_rejected(client, make_account, pay):
    alice = make_account("Alice")
    bob = make_account("Bob")

    r = pay(alice, bob, amount=-100)

    assert r.status_code == 422


def test_amount_at_the_cap_is_accepted(client, make_account, pay, balance_of):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")

    r = pay(bank, alice, amount=999999999999)

    assert r.status_code == 200
    assert balance_of(alice) == 999999999999
    assert balance_of(bank) == -999999999999


def test_amount_over_the_cap_is_rejected(client, make_account, pay, balance_of):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")

    r = pay(bank, alice, amount=1000000000000)

    assert r.status_code == 422
    assert balance_of(alice) == 0