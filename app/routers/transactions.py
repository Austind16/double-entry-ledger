import psycopg
from fastapi import APIRouter, HTTPException

from ..db import pool
from ..ledger_core import post_lines
from ..log import logger

router = APIRouter(prefix="/transactions", tags=["transactions"])

@router.post("/{transaction_id}/reverse")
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


@router.get("/{transaction_id}")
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