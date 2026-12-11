"""Apply the SQL files in db/migrations to the database in DATABASE_URL, in name order.

Each file runs once, in its own transaction, and is recorded in schema_migrations.
To change the schema, add a new numbered file; never edit one that has been applied.

    uv run python db/migrate.py
"""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def main() -> None:
    load_dotenv()
    # autocommit, so each conn.transaction() below is a real transaction of its own.
    # prepare_threshold=None: Neon's pooled endpoint doesn't support prepared statements.
    with psycopg.connect(
        os.environ["DATABASE_URL"], autocommit=True, prepare_threshold=None
    ) as conn:
        conn.execute(
            "create table if not exists schema_migrations ("
            " name text primary key, applied_at timestamptz not null default now())"
        )
        applied = {row[0] for row in conn.execute("select name from schema_migrations")}

        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in applied:
                continue
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute("insert into schema_migrations (name) values (%s)", [path.name])
            print(f"applied {path.name}")
    print("database is up to date")


if __name__ == "__main__":
    main()
