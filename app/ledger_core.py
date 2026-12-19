from fastapi import HTTPException

from .db import pool
from .schemas import AccountIn, TransferIn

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