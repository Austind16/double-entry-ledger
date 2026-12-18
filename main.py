import os
import random
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query, Header, Request

import logging
import uuid
from contextvars import ContextVar


import psycopg
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field


DB_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5433/ledger")
MAX_ATTEMPTS = 3


request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True


logger = logging.getLogger("ledger")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(request_id)s] %(message)s")
    )
    handler.addFilter(RequestIdFilter())
    logger.addHandler(handler)
    logger.propagate = False


pool = ConnectionPool(DB_URL, min_size=2, max_size=10, open=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    yield
    pool.close()

app = FastAPI(title="Ledger", lifespan=lifespan)

@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = uuid.uuid4().hex[:8]
    token = request_id_var.set(request_id)
    start = time.perf_counter()
    try:
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        logger.info(
            "%s %s -> %s in %.0f ms",
            request.method, request.url.path, response.status_code, ms,
        )
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        request_id_var.reset(token)


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    is_system: bool = False


class TransferIn(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: int = Field(gt=0, le = 999999999999,description="in paise, e.g. 50000 = Rs 500", strict  = True)
    description: str | None = None


def replay(key: str, body: TransferIn) -> dict:
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT t.id, e.account_id, e.amount, e.balance_after "
            "FROM transactions t JOIN entries e ON e.transaction_id = t.id "
            "WHERE t.idempotency_key = %s",
            (key,),
        ).fetchall()
    tx_id = rows[0][0]
    sent = next(r for r in rows if r[2] < 0)
    received = next(r for r in rows if r[2] > 0)
    same = (
            sent[1] == body.from_account_id
            and received[1] == body.to_account_id
            and received[2] == body.amount
    )
    if not same:
        raise HTTPException(409, "Idempotency key already used for a different payment")

    return {
        "transaction_id": tx_id,
        "amount": body.amount,
        "from_balance_after": sent[3],
        "to_balance_after": received[3],
        "replayed": True,
    }


def post_lines(conn, tx_id: int, lines: list[tuple[int, int]]) -> dict[int, int]:
    balances = {}
    for account_id, amount in lines:
        row = conn.execute(
            "UPDATE accounts SET balance = balance + %s "
            "WHERE id = %s RETURNING balance",
            (amount, account_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, f"Account {account_id} not found")
        balances[account_id] = row[0]
        conn.execute(
            "INSERT INTO entries (transaction_id, account_id, amount, balance_after) "
            "VALUES (%s, %s, %s, %s)",
            (tx_id, account_id, amount, row[0]),
        )
    return balances
              

@app.post("/accounts")
def create_account(body: AccountIn):
    with pool.connection() as conn:
        row = conn.execute(
            "INSERT INTO accounts (name, is_system) VALUES (%s, %s) RETURNING id",
            (body.name, body.is_system),
        ).fetchone()
    return {"id": row[0], "name": body.name, "is_system": body.is_system}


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


@app.post("/transactions/{transaction_id}/reverse")
def reverse(transaction_id: int):
    try:
        with pool.connection() as conn:
            original = conn.execute(
                "SELECT reverses_transaction_id FROM transactions WHERE id = %s",
                (transaction_id,),
            ).fetchone()
            if original is None:
                raise HTTPException(404, "Transaction not found")
            if original[0] is not None:
                raise HTTPException(409, "A reversal can't be reversed")

            rows = conn.execute(
                "SELECT account_id, amount FROM entries WHERE transaction_id = %s",
                (transaction_id,),
            ).fetchall()
            lines = sorted((account_id, -amount) for account_id, amount in rows)
            tx_id = conn.execute(
                "INSERT INTO transactions (description, reverses_transaction_id) "
                "VALUES (%s, %s) RETURNING id",
                (f"Reversal of transaction {transaction_id}", transaction_id),
            ).fetchone()[0]
            balances = post_lines(conn, tx_id, lines)
    except psycopg.errors.UniqueViolation as e:
        if e.diag.constraint_name == "transactions_reverses_transaction_id_key":
            raise HTTPException(409, "Transaction was already reversed")
        raise
    except psycopg.errors.CheckViolation as e:
        if e.diag.constraint_name == "no_overdraft":
            raise HTTPException(409, "Insufficient funds to reverse")
        raise

    logger.info("reversal ok tx=%s reverses=%s", tx_id, transaction_id)

    return {
        "transaction_id": tx_id,
        "reverses_transaction_id": transaction_id,
        "balances_after": [
            {"account_id": a, "balance": b} for a, b in balances.items()
        ],
    }


@app.get("/accounts/{account_id}/balance")
def balance(account_id: int):
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT balance FROM accounts WHERE id = %s", (account_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Account not found")
    return {"account_id": account_id, "balance_paise": row[0]}

@app.get("/accounts/{account_id}/entries")
def statement(
    account_id: int,
    limit: int = Query(50, ge=1, le=200),
    before_id: int | None = None,
):
    """Newest first. To get the next page, pass the previous page's next_before_id."""
    with pool.connection() as conn:
        if not conn.execute(
            "SELECT 1 FROM accounts WHERE id = %s", (account_id,)
        ).fetchone():
            raise HTTPException(404, "Account not found")

        if before_id is None:
            rows = conn.execute(
                "SELECT id, transaction_id, amount, balance_after, created_at "
                "FROM entries WHERE account_id = %s ORDER BY id DESC LIMIT %s",
                (account_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, transaction_id, amount, balance_after, created_at "
                "FROM entries WHERE account_id = %s AND id < %s "
                "ORDER BY id DESC LIMIT %s",
                (account_id, before_id, limit),
            ).fetchall()

    items = [
        {
            "entry_id": r[0],
            "transaction_id": r[1],
            "amount": r[2],
            "balance_after": r[3],
            "created_at": r[4].isoformat(),
        }
        for r in rows
    ]
    return {
        "items": items,
        "next_before_id": items[-1]["entry_id"] if len(items) == limit else None,
    }


@app.get("/transactions/{transaction_id}")
def get_transaction(transaction_id: int):
    with pool.connection() as conn:
        tx = conn.execute(
            "SELECT id, description, created_at, reverses_transaction_id "
            "FROM transactions WHERE id = %s",
            (transaction_id,),
        ).fetchone()
        if tx is None:
            raise HTTPException(404, "Transaction not found")

        entries = conn.execute(
            "SELECT id, account_id, amount, balance_after "
            "FROM entries WHERE transaction_id = %s ORDER BY id",
            (transaction_id,),
        ).fetchall()

        reversed_row = conn.execute(
            "SELECT id FROM transactions WHERE reverses_transaction_id = %s",
            (transaction_id,),
        ).fetchone()

        reversed_by = reversed_row[0] if reversed_row else None

    return {
        "transaction_id": tx[0],
        "description": tx[1],
        "created_at": tx[2].isoformat(),
        "reverses_transaction_id": tx[3],
        "reversed_by_transaction_id": reversed_by,
        "entries": [
            {"entry_id": e[0], "account_id": e[1], "amount": e[2], "balance_after": e[3]}
            for e in entries
        ],
    }


@app.get("/admin/reconcile")
def reconcile():
    with pool.connection() as conn:
        total = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM entries"
        ).fetchone()[0]
        unbalanced = conn.execute(
            "SELECT transaction_id FROM entries "
            "GROUP BY transaction_id HAVING SUM(amount) <> 0 LIMIT 20"
        ).fetchall()
        drifted = conn.execute(
            "SELECT a.id, a.balance, COALESCE(SUM(e.amount), 0) "
            "FROM accounts a LEFT JOIN entries e ON e.account_id = a.id "
            "GROUP BY a.id "
            "HAVING a.balance <> COALESCE(SUM(e.amount), 0) LIMIT 20"
        ).fetchall()

    return {
        "ok": int(total) == 0 and not unbalanced and not drifted,
        "total_of_all_entries": int(total),
        "unbalanced_transactions": [r[0] for r in unbalanced],
        "accounts_with_wrong_balance": [
            {"account_id": r[0], "stored": r[1], "from_entries": int(r[2])}
            for r in drifted
        ],
    }