from fastapi import APIRouter

from ..db import pool

router  = APIRouter(prefix="/admin", tags=["admin"])

@router.get("/reconcile")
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