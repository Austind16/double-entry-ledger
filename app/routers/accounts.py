from fastapi import APIRouter, HTTPException, Query

from ..db import pool
from ..schemas import AccountIn

router  = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post("")
def create_account(body: AccountIn):
    with pool.connection() as conn:
        row = conn.execute(
            "INSERT INTO accounts (name, is_system) VALUES (%s, %s) RETURNING id",
            (body.name, body.is_system),
        ).fetchone()
    return {"id": row[0], "name": body.name, "is_system": body.is_system}


@router.get("/{account_id}/balance")
def balance(account_id: int):
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT balance FROM accounts WHERE id = %s", (account_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Account not found")
    return {"account_id": account_id, "balance_paise": row[0]}


@router.get("/{account_id}/entries")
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