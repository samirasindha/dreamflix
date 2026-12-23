"""Apply db/migrations/*.sql in order. Each file runs once, in its own
transaction, and is recorded in schema_migrations.

    .venv/bin/python scripts/migrate.py
"""
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "db" / "migrations"


def main() -> int:
    load_dotenv(ROOT / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set (copy .env.example to .env)")
        return 1

    with psycopg.connect(url) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                   filename   text PRIMARY KEY,
                   applied_at timestamptz NOT NULL DEFAULT now())"""
        )
        conn.commit()
        done = {r[0] for r in conn.execute("SELECT filename FROM schema_migrations")}

        files = sorted(MIGRATIONS.glob("*.sql"))
        pending = [f for f in files if f.name not in done]
        if not pending:
            print(f"Up to date ({len(files)} migrations applied).")
            return 0

        for f in pending:
            print(f"Applying {f.name}")
            with conn.transaction():
                conn.execute(f.read_text())
                conn.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (f.name,))
        print(f"Applied {len(pending)} migration(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
