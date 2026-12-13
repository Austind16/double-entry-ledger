import os
from pathlib import Path

import psycopg


DB_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5433/ledger"
)


def main():
    with psycopg.connect(DB_URL) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations(
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        # if no migrations folder found then throw an error using system exit
        if not (Path(__file__).parent / "migrations").exists():
            print("No migrations folder found")
            exit(1)
        files = sorted((Path(__file__).parent / "migrations").glob("*.sql"))
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        applied = {row[0] for row in rows}
        for f in files:
            if f.name in applied:
                continue
            print("applying", f.name)
            sql = f.read_text(encoding="utf-8")
            conn.execute(sql)
            conn.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s)", (f.name,)
            )
            conn.commit()

        print("files:", [f.name for f in files])
        print("applied:", applied)


if __name__ == "__main__":
    main()