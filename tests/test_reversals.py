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
    assert alice_balance == 0
    assert bank_balance == 0