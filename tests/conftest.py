import os

os.environ["DATABASE_URL"] = "postgresql://postgres:postgres@localhost:5433/ledger_test"

import pytest
from fastapi.testclient import TestClient

from app.main import app

@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c

@pytest.fixture
def make_account(client):
    def _make(name="acct", is_system=False):
        r = client.post("/accounts", json={"name": name, "is_system": is_system})
        return r.json()["id"]
    return _make