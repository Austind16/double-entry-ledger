# Double-Entry Ledger

A small backend that moves money between accounts the way a real ledger does: every payment is recorded as a pair of entries that cancel out, history can never be edited, and mistakes are fixed by adding a reversal instead of changing the past.

Built with **FastAPI** and **PostgreSQL** as a learning project in fintech backend fundamentals. The interesting part is not the endpoints, it is the set of failure cases I deliberately tried to cause and then proved were handled (see [Experiments](#experiments-i-broke-it-on-purpose)).

## What it does

- Creates accounts and transfers money between them
- Records every transfer as two entries (money out, money in) that always sum to zero
- Keeps a stored balance per account and checks it against the entries with a reconcile endpoint
- Prevents overdrafts (except for system accounts such as a bank)
- Makes retries safe with idempotency keys, so a repeated request never pays twice
- Reverses a payment by recording the opposite payment, never by editing or deleting history
- Blocks any `UPDATE`, `DELETE` or `TRUNCATE` on the ledger tables at the database level
- Retries a transfer automatically if PostgreSQL cancels it because of a deadlock, and returns a `503` with a `Retry-After` header if it still can't go through
- Tags every request with a request id (log lines and an `X-Request-ID` response header), so one payment can be traced through its retries

## Design decisions

| Decision | Why |
| --- | --- |
| Amounts are integers in **paise** (50000 = Rs 500) | Floats can't represent money exactly. Integers can. |
| Every transfer writes two entries that sum to zero | This is double-entry bookkeeping. Money is never created or lost, only moved. |
| Each entry stores `balance_after` | A statement can be read straight from the entries, and any balance can be re-checked later. |
| `no_overdraft` CHECK constraint on accounts | The database refuses a negative balance, even if the API code has a bug. System accounts are exempt so a bank account can fund others. |
| Account rows are locked in **account id order** | Two opposite payments (A to B and B to A) can't each hold one account and wait for the other. |
| Idempotency key stored with a `UNIQUE` rule | When identical requests arrive together, the database decides which one wins. No timing gap for application code to miss. |
| Reversal = the original lines with every sign flipped | Works for any payment, and `UNIQUE` on `reverses_transaction_id` means a payment can be reversed only once. |
| Append-only triggers on `entries` and `transactions` | History stays trustworthy even against bugs and manual mistakes. |
| Own migration runner with a `schema_migrations` table | Each numbered SQL file is applied once, in order, so the database structure is reproducible. |
| Retry on deadlock (up to 3 attempts, growing wait with a little randomness) | Ordered locking prevents deadlocks, but PostgreSQL can still cancel a transfer in rare cases. A cancelled attempt rolls back completely, so retrying can't pay twice. If every attempt fails, the API returns `503` with `Retry-After`. |
| Request id stored in a context variable and added to every log line | Concurrent requests interleave in the log. The id lets you pull out the lines that belong to one request. |
| Code split into `config`, `db`, `log`, `schemas`, `ledger_core` and `routers` | Each file has one job, and imports only point one way (see [Project structure](#project-structure)), so there are no circular imports. |

## Data model

```mermaid
erDiagram
    ACCOUNTS ||--o{ ENTRIES : "has"
    TRANSACTIONS ||--|{ ENTRIES : "contains"
    ACCOUNTS {
        bigint id PK
        text name
        boolean is_system
        bigint balance
    }
    TRANSACTIONS {
        bigint id PK
        text description
        text idempotency_key UK
        bigint reverses_transaction_id UK
    }
    ENTRIES {
        bigint id PK
        bigint transaction_id FK
        bigint account_id FK
        bigint amount
        bigint balance_after
    }
```

A reversal is a normal transaction whose `reverses_transaction_id` points at the original.

## API

| Method | Path | What it does |
| --- | --- | --- |
| `POST` | `/accounts` | Create an account (`name`, optional `is_system`) |
| `POST` | `/transfers` | Move money between two accounts. Optional `Idempotency-Key` header |
| `POST` | `/transactions/{id}/reverse` | Reverse a payment by recording the opposite one |
| `GET` | `/transactions/{id}` | One payment with both of its entries, plus links to the payment it reverses or the reversal that undid it |
| `GET` | `/accounts/{id}/balance` | Current balance in paise |
| `GET` | `/accounts/{id}/entries` | Statement, newest first, paged with `limit` and `before_id` |
| `GET` | `/admin/reconcile` | Checks that the books add up |

Interactive docs are available at `http://127.0.0.1:8000/docs` once the server is running.

### Example

```json
POST /transfers
Idempotency-Key: pay-001

{
  "from_account_id": 2,
  "to_account_id": 3,
  "amount": 50000,
  "description": "Payment for services"
}
```

Sending the same request again returns the same `transaction_id` with `"replayed": true`, and the balance does not move a second time. Reusing the key for a different payment returns `409`.

### Status codes

| Code | When |
| --- | --- |
| `400` | Sending money to the same account |
| `404` | Account or transaction not found |
| `409` | The request conflicts with what is already stored: key reused for a different payment, payment already reversed, reversal of a reversal, insufficient funds |
| `422` | Invalid input, such as a non-integer amount or a non-integer id in the path |
| `503` | A deadlock happened on every attempt. Temporary, retry after the `Retry-After` header |

### Reversal rules

- A payment can be reversed once. A second attempt returns `409`.
- A reversal can't itself be reversed (`409`).
- If the receiver has already spent the money, the reversal returns `409` (insufficient funds) and nothing changes.

### What reconcile checks

`/admin/reconcile` returns `ok: true` only if all of these hold: all entries sum to zero, every transaction's entries sum to zero, and every account's stored balance equals the sum of its entries.

### Logs

Every log line carries the request id, and the same id is returned in the `X-Request-ID` response header:

```
2026-12-19 13:09:33,317 INFO [6a6a44b5] transfer ok tx=1 from=1 to=2 amount=1000000
2026-12-19 13:09:33,318 INFO [6a6a44b5] POST /transfers -> 200 in 17 ms
```

Each deadlock attempt is logged as a `WARNING`, and giving up after the last attempt is logged as an `ERROR`.

## Running it locally

You need Python 3.10 or newer and Docker.

**1. Clone and install**

```powershell
git clone https://github.com/Austind16/double-entry-ledger.git
cd double-entry-ledger
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

On macOS or Linux, activate with `source .venv/bin/activate` instead.

**2. Start PostgreSQL in Docker**

```powershell
docker run --name ledger-db -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=ledger -p 5433:5432 -d postgres:16
```

The database is published on port **5433** so it doesn't clash with a PostgreSQL already installed on port 5432.

**3. Create the tables**

```powershell
python migrate.py
```

This applies every file in `migrations/` that hasn't been applied yet.

**4. Start the API**

```powershell
uvicorn app.main:app --port 8000
```

Run this from the project root (the folder that contains `app/`). `app.main:app` means the variable `app` inside the file `app/main.py`. Add `--reload` while developing so the server restarts when you change code.

By default the app connects to `postgresql://postgres:postgres@localhost:5433/ledger`. Set the `DATABASE_URL` environment variable to point somewhere else.

**5. Optional: load sample data**

```powershell
python scripts/seed.py
```

### Resetting the development database

The ledger tables are append-only, so you can't clear them with `DELETE` or `TRUNCATE`. To start fresh, stop the API, drop and recreate the database, then run the migrations again:

```powershell
docker exec ledger-db psql -U postgres -c "DROP DATABASE ledger WITH (FORCE);"
docker exec ledger-db psql -U postgres -c "CREATE DATABASE ledger;"
python migrate.py
```

## Experiments: I broke it on purpose

The scripts in the `scripts/` folder are not unit tests. Each one tries to cause a specific failure and shows what happens. Run them from the project root, for example `python scripts/race_test.py`. Run `python scripts/reconcile.py` after any of them: it calls `/admin/reconcile`, prints `BOOKS BALANCE` if everything adds up, and exits with code 1 if it doesn't.

| Script | What it does | Result |
| --- | --- | --- |
| `race_test.py` | Sends 10 identical payments with the same idempotency key at the same moment | All 10 return success, one real payment, nine replays, balance moved once |
| `deadlock_test.py` | Sends 100 payments at once, 50 from A to B and 50 from B to A | With ordered locking: 100 of 100 succeed in about 1 to 2 seconds. With the ordering temporarily removed and no retry: 16 of 100 failed with a deadlock error. With the ordering removed and the retry in place: 89 succeeded and 11 returned `503` after three attempts, and the books still balanced |
| `reversal_test.py` | Fires 10 simultaneous reversals of the same payment | One reversal goes through (`200`), the other nine are rejected (`409`) |

The ordering is the cure, and the retry is the safety net. Without ordering, the run takes far longer (around 22 seconds), because PostgreSQL waits `deadlock_timeout` (1 second by default) before it detects each deadlock.

To reproduce the deadlock, temporarily remove `sorted(...)` from the `lines` assignment in `app/routers/transfers.py`, restart the server (needed if you don't use `--reload`), rerun `python scripts/deadlock_test.py`, then put it back.

I also tried to edit and delete ledger rows directly in the database. The append-only triggers rejected every attempt, including `TRUNCATE`.

## Project structure

```
app/
  main.py            Creates the FastAPI app, opens the connection pool, adds the request-id middleware, includes the routers
  config.py          Settings: DATABASE_URL and MAX_ATTEMPTS for the deadlock retry
  db.py              The PostgreSQL connection pool
  log.py             Request-id logging: context variable, log filter, middleware
  schemas.py         Request body shapes and validation (AccountIn, TransferIn)
  ledger_core.py     Money-moving logic: post_lines (writes entries) and replay (idempotent replays)
  routers/
    accounts.py      POST /accounts, balance, statement
    transfers.py     POST /transfers, including the deadlock retry
    transactions.py  GET one transaction, POST reverse
    admin.py         GET /admin/reconcile
migrate.py           Applies the SQL files in migrations/ once, in order
migrations/          001 initial tables, 002 idempotency key, 003 reversals, 004 append-only triggers
scripts/             Experiments and helpers that call the running API (run from the project root)
  seed.py            Creates sample accounts and transfers
  race_test.py       Idempotency race experiment
  deadlock_test.py   Lock-ordering and retry experiment
  reversal_test.py   Reversal race experiment
  reconcile.py       Read-only check that the books balance, to run after the experiments
requirements.txt     Python dependencies
```

Imports only point one way: `config`, `db`, `log` and `schemas` import nothing from the other app files, `ledger_core` and the routers import from those, and only `main.py` imports the routers. That keeps circular imports out.

## Limitations and what's next

- **The append-only triggers can be dropped** by anyone with full control of the database. In production, the app would connect with a database role that only has `INSERT` and `SELECT` on the ledger tables.
- No authentication yet, so any caller can move money between any accounts.
- The money-moving code raises HTTP errors directly. A cleaner design would raise plain Python errors and convert them to HTTP responses in the routers.
- Planned: basic authentication, an automated pytest suite on a separate test database, a single-command Docker setup for the API and database together, CI with GitHub Actions, and a simple load test.