from psycopg_pool import ConnectionPool

from .config import DB_URL

pool = ConnectionPool(DB_URL, min_size=2, max_size=10, open=False)