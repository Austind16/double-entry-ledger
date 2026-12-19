from .db import pool
from .log import add_request_id

from contextlib import asynccontextmanager
from fastapi import FastAPI

import psycopg

@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    yield
    pool.close()

app = FastAPI(title="Ledger", lifespan=lifespan)

app.middleware("http")(add_request_id)

from .routers import accounts, admin, transactions, transfers
app.include_router(admin.router)
app.include_router(accounts.router)
app.include_router(transactions.router)
app.include_router(transfers.router)