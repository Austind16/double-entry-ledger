from .config import MAX_ATTEMPTS
from .db import pool
from .schemas import AccountIn, TransferIn
from .ledger_core import post_lines, replay
from .log import add_request_id, logger

import random
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException

import psycopg


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    yield
    pool.close()

app = FastAPI(title="Ledger", lifespan=lifespan)

app.middleware("http")(add_request_id)

from .routers import accounts, admin, transactions
app.include_router(admin.router)
app.include_router(accounts.router)
app.include_router(transactions.router)

@app.post("/transfers")
def transfer(body: TransferIn, idempotency_key: str | None = Header(default=None, min_length=1, max_length=100)):
    if body.from_account_id == body.to_account_id:
        raise HTTPException(400, "Cannot send money to the same account")
    lines = sorted(
        [(body.from_account_id, -body.amount), (body.to_account_id, body.amount)]
    )
    assert sum(amount for _, amount in lines) == 0, "Unbalanced transaction"
    balances = {}
    for attempt in range(MAX_ATTEMPTS):
        try:
            with pool.connection() as conn:
                tx_id = conn.execute(
                    "INSERT INTO transactions (description, idempotency_key) VALUES (%s, %s) RETURNING id",
                    (body.description, idempotency_key),
                ).fetchone()[0]
                balances = post_lines(conn, tx_id, lines)
            break
        except psycopg.errors.DeadlockDetected:
            logger.warning("deadlock detected (attempt %s/%s)", attempt + 1, MAX_ATTEMPTS)
            if attempt == MAX_ATTEMPTS - 1:
                logger.error("giving up after %s attempts", MAX_ATTEMPTS)
                raise HTTPException(503, "Too busy right now, please retry", headers={"Retry-After": "1"},)
            time.sleep(0.05 * 2 ** attempt + random.uniform(0, 0.05))

        except psycopg.errors.UniqueViolation as e:
            if e.diag.constraint_name == "transactions_idempotency_key_key":
                return replay(idempotency_key, body)
            raise
        except psycopg.errors.CheckViolation as e:
            if e.diag.constraint_name == "no_overdraft":
                raise HTTPException(409, "Insufficient funds")
            raise

    logger.info(
        "transfer ok tx=%s from=%s to=%s amount=%s",
        tx_id, body.from_account_id, body.to_account_id, body.amount,
    )
    
    return {
        "transaction_id": tx_id,
        "amount": body.amount,
        "from_balance_after": balances[body.from_account_id],
        "to_balance_after": balances[body.to_account_id],
    }