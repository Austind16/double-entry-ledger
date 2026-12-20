def test_transfer_moves_money(client, make_account):
    bank = make_account("Bank", is_system=True)
    alice = make_account("Alice")
    r = client.post("/transfers", json={
        "from_account_id": bank, "to_account_id": alice, "amount": 50000,
    })
    assert r.status_code == 200
    assert r.json()["to_balance_after"] == 50000
    assert r.json()["from_balance_after"] == -50000