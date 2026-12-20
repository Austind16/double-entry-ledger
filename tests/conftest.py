import os


os.environ["DATABASE_URL"] = "postgresql://postgres:postgres@localhost:5433/ledger_test"

from app.db import pool

import pytest
from fastapi.testclient import TestClient

from app.main import app

@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        with pool.connection() as conn:
            db_name = conn.execute("SELECT current_database()").fetchone()[0]
        assert db_name == "ledger_test", f"Refusing to run: connected to {db_name}"
        yield c

@pytest.fixture
def make_account(client):
    def _make(name="acct", is_system=False):
        r = client.post("/accounts", json={"name": name, "is_system": is_system})
        return r.json()["id"]
    return _make