def test_reversal_restores_balances(client, make_account, pay, balance_of):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    original_id = pay(bank, alice).json()["transaction_id"]

    r = client.post(f"/transactions/{original_id}/reverse")

    assert r.status_code == 200
    assert r.json()["reverses_transaction_id"] == original_id
    assert balance_of(alice) == 0
    assert balance_of(bank) == 0

def test_reversing_twice_is_rejected(client, make_account, pay, balance_of):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    original_id = pay(bank, alice).json()["transaction_id"]

    r1 = client.post(f"/transactions/{original_id}/reverse")
    assert r1.status_code == 200
    assert balance_of(alice) == 0
    assert balance_of(bank) == 0

    r2 = client.post(f"/transactions/{original_id}/reverse")
    assert r2.status_code == 409
    assert r2.json()["detail"] == "Transaction was already reversed"

    assert balance_of(alice) == 0
    assert balance_of(bank) == 0

def test_reversing_a_reversal_is_rejected(client, make_account, pay, balance_of):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    original_id = pay(bank, alice).json()["transaction_id"]

    r1 = client.post(f"/transactions/{original_id}/reverse")
    assert r1.status_code == 200
    reversal_id = r1.json()["transaction_id"]

    r2 = client.post(f"/transactions/{reversal_id}/reverse")
    assert r2.status_code == 409
    assert balance_of(alice) == 0
    assert balance_of(bank) == 0
    assert r2.json()["detail"] == "A reversal can't be reversed"

def test_reversal_refused_when_receiver_already_spent_money(client, make_account, pay, balance_of):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    bob = make_account("Bob")

    pay1 = pay(bank, alice)
    pay2 = pay(alice, bob)
    assert pay1.status_code == 200
    assert pay2.status_code == 200

    original_id = pay1.json()["transaction_id"]

    r = client.post(f"/transactions/{original_id}/reverse")
    assert r.status_code == 409
    assert r.json()["detail"] == "Insufficient funds to reverse"

    alice_balance = balance_of(alice)
    bob_balance = balance_of(bob)
    bank_balance = balance_of(bank)
    assert alice_balance == 0
    assert bob_balance == 50000
    assert bank_balance == -50000

def test_reversing_nonexistent_transaction(client):
    r = client.post("/transactions/999999999/reverse")
    assert r.status_code == 404
    assert r.json()["detail"] == "Transaction not found"