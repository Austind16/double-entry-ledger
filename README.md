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
- Is covered by an automated pytest suite that runs against its own test database

## Design decisions

| Decision | Why |
| --- | --- |
| Amounts are integers in **paise** (50000 = Rs 500) | Floats can't represent money exactly. Integers can. |
| Every transfer writes two entries that sum to zero | This is double-entry bookkeeping. Money is never created or lost, only moved. |
| Each entry stores `balance_after` | A statement can be read straight from the entries, and any balance can be re-checked later. |
| `no_overdraft` CHECK constraint on accounts | The database refuses a negative balance, even if the API code has a bug. System accounts are exempt so a bank account can fund others. |
| Account rows are locked in **account id order** | Two opposite payments (A to B and B to A) can't each hold one account and wait for the other. |
| Idempotency key chosen by the caller and stored with a `UNIQUE` rule | Only the caller knows that two requests are the same payment sent twice. When identical requests arrive together, the database decides which one wins, so there is no timing gap for application code to miss. |
| Reversal = the original lines with every sign flipped | Works for any payment, and `UNIQUE` on `reverses_transaction_id` means a payment can be reversed only once. |
| Append-only triggers on `entries` and `transactions` | History stays trustworthy even against bugs and manual mistakes. |
| Plain SQL with `psycopg` instead of an ORM | A ledger's correctness depends on exact statements: one atomic `UPDATE ... SET balance = balance + x`, locks taken in a fixed order, and named constraints the code reacts to. Writing the SQL by hand keeps each of those visible. |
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

```http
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

The key is chosen by the caller, for example a random UUID created once per payment and reused on every retry of that payment. The server can't invent it, because without the caller's key a retry looks exactly like a brand-new payment.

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

You need Python 3.10 or newer and Docker. It is developed on Python 3.14, and the test suite also ran on Python 3.12.

**1. Clone and install**

```powershell
git clone https://github.com/Austind16/double-entry-ledger.git
cd double-entry-ledger
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

On macOS or Linux, activate with `source .venv/bin/activate` instead. `requirements.txt` holds only what the API needs to run. `requirements-dev.txt` includes it and adds what the tests and the scripts need (`pytest`, `httpx2` and `requests`).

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

`python migrate.py` follows the `DATABASE_URL` environment variable, so make sure it is not set to something else in your terminal (`echo $env:DATABASE_URL` should print nothing).

## Testing

The tests run against their own database, `ledger_test`, so they never touch your development data. They expect PostgreSQL on `localhost` port 5433, as in the Docker command above.

**One-time setup** (after the steps in [Running it locally](#running-it-locally)):

```powershell
docker exec ledger-db psql -U postgres -c "CREATE DATABASE ledger_test;"
```

**Run the tests**

```powershell
python -m pytest -v
```

You do not need to create any tables or set any environment variable. `tests/conftest.py` points the app at `ledger_test`, runs `migrate.py` against it, and refuses to start unless the connection really is to a database called `ledger_test`. Every test creates its own accounts, so the suite can be run as often as you like.

What the suite covers:

- **Accounts:** creating an account, and the name length rules (empty and 101 characters are rejected, 100 is accepted)
- **Transfers:** balances move correctly, overdrafts are refused, the same account can't be both sides, zero, negative and string amounts are rejected, the amount cap works at its boundary, and a payment involving an unknown account is rolled back completely
- **Idempotency:** the same key replays the payment without moving money twice, and the same key with a different payment is rejected
- **Reversals:** balances are restored, a payment can be reversed only once, a reversal can't be reversed, a reversal is refused when the receiver already spent the money, and an unknown id returns `404`

The race and deadlock experiments need real threads and a running server, so they are scripts (see below) rather than pytest tests.

## Experiments: I broke it on purpose

The scripts in the `scripts/` folder are not unit tests. Each one tries to cause a specific failure and shows what happens. Run them from the project root against a running API, for example `python scripts/race_test.py`. Run `python scripts/reconcile.py` after any of them: it calls `/admin/reconcile`, prints `BOOKS BALANCE` if everything adds up, and exits with code 1 if it doesn't.

| Script | What it does | Result |
| --- | --- | --- |
| `race_test.py` | Sends 10 identical payments with the same idempotency key at the same moment | All 10 return success, one real payment, nine replays, balance moved once |
| `deadlock_test.py` | Sends 100 payments at once, 50 from A to B and 50 from B to A | With ordered locking: 100 of 100 succeed in about a second, with no warnings logged. With the ordering temporarily removed and no retry: 16 of 100 failed with a deadlock error. With the ordering removed and the retry in place, results vary from run to run: in one run 93 succeeded and 7 returned `503` after three attempts (about 12 seconds), in another 89 and 11 (about 22 seconds). No money was lost in any of them |
| `reversal_test.py` | Fires 10 simultaneous reversals of the same payment | One reversal goes through (`200`), the other nine are rejected (`409`) |

The ordering is the cure, and the retry is the safety net. Without ordering, the runs take far longer, because PostgreSQL waits `deadlock_timeout` (1 second by default) before it detects each deadlock.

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
tests/
  conftest.py        Test database setup, safety guard and shared helpers (make_account, pay, balance_of)
  test_accounts.py   Account creation and name validation
  test_transfers.py  Transfers, validation, overdrafts, idempotency and edge cases
  test_reversals.py  The reversal rules
scripts/             Experiments and helpers that call the running API (run from the project root)
  seed.py            Creates sample accounts and transfers
  race_test.py       Idempotency race experiment
  deadlock_test.py   Lock-ordering and retry experiment
  reversal_test.py   Reversal race experiment
  reconcile.py       Read-only check that the books balance, to run after the experiments
migrate.py           Applies the SQL files in migrations/ once, in order
migrations/          001 initial tables, 002 idempotency key, 003 reversals, 004 append-only triggers
pytest.ini           Tells pytest to look only in tests/ and where to find the app package
requirements.txt     Pinned dependencies needed to run the API
requirements-dev.txt Adds pytest, httpx2 and requests for the tests and scripts
```

Imports only point one way: `config`, `db`, `log` and `schemas` import nothing from the other app files, `ledger_core` and the routers import from those, and only `main.py` imports the routers. That keeps circular imports out.

## Limitations and what's next

- **The append-only triggers can be dropped** by anyone with full control of the database. In production, the app would connect with a database role that only has `INSERT` and `SELECT` on the ledger tables.
- **Account balances are a stored copy.** The triggers protect `entries` and `transactions`, not `accounts`, because balances have to change. `/admin/reconcile` detects any difference between a stored balance and its entries.
- **Nothing in the database forces a transaction's entries to sum to zero.** The code always builds balanced pairs and reconcile verifies it, but a deferred constraint trigger could enforce it at commit time.
- **Idempotency keys are optional and global.** A caller that sends no key gets no protection against a repeated request, and two different callers could collide on the same key. A real system would scope keys to a customer.
- No authentication yet, so any caller can move money between any accounts.
- The money-moving code raises HTTP errors directly. A cleaner design would raise plain Python errors and convert them to HTTP responses in the routers.
- The database credentials in this README (`postgres` / `postgres`) are for local development only.
- Planned: basic authentication, a single-command Docker setup for the API and database together, CI with GitHub Actions, a simple load test, and more tests for statements and paging and for the reconcile endpoint.