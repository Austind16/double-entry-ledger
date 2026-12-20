import os

os.environ["DATABASE_URL"] = "postgresql://postgres:postgres@localhost:5433/ledger_test"

import pytest
from fastapi.testclient import TestClient

from app.main import app

@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c