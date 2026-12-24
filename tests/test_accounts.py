def test_create_account(client):
    r = client.post("/accounts", json={"name":"Test Account"})
    assert r.status_code == 200
    assert r.json()["name"] == "Test Account"
    assert r.json()["is_system"] is False


def test_empty_name_is_rejected(client):
    r = client.post("/accounts", json={"name":""})
    assert r.status_code == 422


def test_name_of_100_characters_is_accepted(client):
    r = client.post("/accounts", json={"name":"x"*100})
    assert r.status_code == 200


def test_name_of_101_characters_is_rejected(client):
    r = client.post("/accounts", json={"name":"x"*101})
    assert r.status_code == 422