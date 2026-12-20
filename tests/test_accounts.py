def test_create_account(client):
    r = client.post("/accounts", json={"name":"Test Account"})
    assert r.status_code == 200
    assert r.json()["name"] == "Test Account"