import os
import subprocess
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "postgresql://postgres:postgres@localhost:5433/ledger_test"

from app.db import pool

import pytest
from fastapi.testclient import TestClient

from app.main import app

@pytest.fixture(scope="session")
def migrated_test_db():
    root = Path(__file__).resolve().parent.parent
    subprocess.run([sys.executable, "migrate.py"], cwd=root, check=True)

@pytest.fixture(scope="session")
def client(migrated_test_db):
    with TestClient(app) as c:
        with pool.connection() as conn:
            db_name = conn.execute("SELECT current_database()").fetchone()[0]
        assert db_name == "ledger_test", f"Refusing to run: connected to {db_name}"
        yield c

@pytest.fixture
def make_account(client):
    def _make(name="acct", is_system=False):
        r = client.post("/accounts", json={"name": name, "is_system": is_system})
        assert r.status_code == 200, r.text
        return r.json()["id"]
    return _make

@pytest.fixture
def pay(client):
    def _pay(sender, receiver, amount=50000, headers=None):
        return client.post("/transfers", json={
            "from_account_id": sender,
            "to_account_id": receiver,
            "amount": amount,
        }, headers=headers)
    return _pay

@pytest.fixture
def balance_of(client):
    def _balance(account_id):
        r = client.get(f"/accounts/{account_id}/balance")
        assert r.status_code == 200, r.text
        return r.json()["balance_paise"]
    return _balance