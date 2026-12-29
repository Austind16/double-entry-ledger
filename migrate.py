import sys
from pathlib import Path

import psycopg

from app.config import DB_URL


def main():
    migrations_dir = Path(__file__).resolve().parent / "migrations"
    if not migrations_dir.is_dir():
        print("No migrations folder found")
        sys.exit(1)

    files = sorted(migrations_dir.glob("*.sql"))
    newly_applied = []

    with psycopg.connect(DB_URL) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations(
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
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
            newly_applied.append(f.name)

    if newly_applied:
        print("newly applied:", newly_applied)
    else:
        print("No new migrations applied")


if __name__ == "__main__":
    main()