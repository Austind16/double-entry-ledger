import os

DB_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5433/ledger"
)
MAX_ATTEMPTS = 3