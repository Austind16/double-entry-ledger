def test_reversal_restores_balances(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    pay = client.post("/transfers", json = {
        "from_account_id": bank, "to_account_id": alice, "amount": 50000,
    })
    original_id = pay.json()["transaction_id"]

    r = client.post(f"/transactions/{original_id}/reverse")

    assert r.status_code == 200
    assert r.json()["reverses_transaction_id"] == original_id

    alice_balance = client.get(f"/accounts/{alice}/balance").json()["balance_paise"]
    bank_balance = client.get(f"/accounts/{bank}/balance").json()["balance_paise"]
    assert alice_balance == 0
    assert bank_balance == 0

def test_reversing_twice_is_rejected(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    pay = client.post("/transfers", json = {
        "from_account_id": bank, "to_account_id": alice, "amount": 50000,
    })
    original_id = pay.json()["transaction_id"]

    r1 = client.post(f"/transactions/{original_id}/reverse")
    assert r1.status_code == 200

    alice_balance = client.get(f"/accounts/{alice}/balance").json()["balance_paise"]
    bank_balance = client.get(f"/accounts/{bank}/balance").json()["balance_paise"]
    assert alice_balance == 0
    assert bank_balance == 0

    r2 = client.post(f"/transactions/{original_id}/reverse")
    assert r2.status_code == 409
    assert r2.json()["detail"] == "Transaction was already reversed"

    alice_after = client.get(f"/accounts/{alice}/balance").json()["balance_paise"]
    bank_after = client.get(f"/accounts/{bank}/balance").json()["balance_paise"]
    assert alice_after == 0
    assert bank_after == 0

def test_reversing_a_reversal_is_rejected(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    pay = client.post("/transfers", json = {
        "from_account_id": bank, "to_account_id": alice, "amount": 50000,
    })
    original_id = pay.json()["transaction_id"]

    r1 = client.post(f"/transactions/{original_id}/reverse")
    assert r1.status_code == 200
    reversal_id = r1.json()["transaction_id"]

    r2 = client.post(f"/transactions/{reversal_id}/reverse")
    assert r2.status_code == 409
    assert r2.json()["detail"] == "A reversal can't be reversed"

def test_reversal_refused_when_receiver_already_spent_money(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    bob = make_account("Bob")

    pay1 = client.post("/transfers", json = {
        "from_account_id": bank, "to_account_id": alice, "amount": 50000,
    })
    pay2 = client.post("/transfers", json = {
        "from_account_id": alice, "to_account_id": bob, "amount": 50000,
    })
    assert pay1.status_code == 200
    assert pay2.status_code == 200

    original_id = pay1.json()["transaction_id"]

    r = client.post(f"/transactions/{original_id}/reverse")
    assert r.status_code == 409
    assert r.json()["detail"] == "Insufficient funds to reverse"

    alice_balance = client.get(f"/accounts/{alice}/balance").json()["balance_paise"]
    bob_balance = client.get(f"/accounts/{bob}/balance").json()["balance_paise"]
    bank_balance = client.get(f"/accounts/{bank}/balance").json()["balance_paise"]
    assert alice_balance == 0
    assert bob_balance == 50000
    assert bank_balance == -50000

def test_reversing_nonexistent_transaction(client):
    r = client.post("/transactions/999999/reverse")
    assert r.status_code == 404
    assert r.json()["detail"] == "Transaction not found"