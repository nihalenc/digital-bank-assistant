"""Create the bank tables, fill them and prepare the assistant's read-only user.

    python scripts/create_database.py

Needs DATABASE_ADMIN_URL in .env. Rebuilds only the "bank" schema, then writes
the read-only connection string to .env as DATABASE_URL.
"""

import os
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
from dotenv import load_dotenv, set_key
from psycopg import sql

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from bank_assistant.config import ENV_FILE, SQL_TIMEOUT_SECONDS  # noqa: E402
from scripts.generate_data import Dataset, generate  # noqa: E402

SCHEMA_FILE = PROJECT_ROOT / "data" / "schema.sql"
READER = "assistant_reader"


def load_tables(cursor: psycopg.Cursor, data: Dataset) -> None:
    cursor.execute("DROP SCHEMA IF EXISTS bank CASCADE")
    cursor.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    for table, rows in data._asdict().items():
        columns = sql.SQL(", ").join(map(sql.Identifier, rows[0]._fields))
        copy = sql.SQL("COPY bank.{} ({}) FROM STDIN").format(sql.Identifier(table), columns)
        with cursor.copy(copy) as stream:  # COPY is much faster than row-by-row INSERT.
            for row in rows:
                stream.write_row(row)
        print(f"  {table:<11}{len(rows):>7,} rows")


def prepare_reader(cursor: psycopg.Cursor, database: str, password: str) -> None:
    """Create a user that can read the bank tables and nothing else."""
    reader = sql.Identifier(READER)
    db = sql.Identifier(database)
    exists = cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [READER]).fetchone()
    action = sql.SQL("ALTER" if exists else "CREATE")
    cursor.execute(
        sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(action, reader, sql.Literal(password))
    )
    cursor.execute(sql.SQL("REVOKE TEMPORARY ON DATABASE {} FROM PUBLIC").format(db))
    cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, reader))
    cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA bank TO {}").format(reader))
    cursor.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA bank TO {}").format(reader))
    # Defaults for every new connection of this user.
    for name, value in {
        "search_path": "bank",
        "default_transaction_read_only": "on",
        "statement_timeout": f"{SQL_TIMEOUT_SECONDS}s",
    }.items():
        cursor.execute(
            sql.SQL("ALTER ROLE {} IN DATABASE {} SET {} = {}").format(
                reader, db, sql.Identifier(name), sql.Literal(value)
            )
        )


def reader_url(admin_url: str, password: str) -> str:
    parts = urlsplit(admin_url)
    host = parts.netloc.rpartition("@")[2]
    return urlunsplit(parts._replace(netloc=f"{READER}:{quote(password, safe='')}@{host}"))


def current_reader_password() -> str | None:
    """Keep the old password on a rebuild, so the published demo keeps working."""
    parts = urlsplit(os.getenv("DATABASE_URL", ""))
    return parts.password if parts.username == READER else None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ENV_FILE)
    admin_url = os.getenv("DATABASE_ADMIN_URL", "").strip()
    if not admin_url:
        print("DATABASE_ADMIN_URL is not set. Add your PostgreSQL connection string to .env.")
        return 1
    if not admin_url.startswith(("postgresql://", "postgres://")):
        print("DATABASE_ADMIN_URL must start with postgresql://. Copy only the address itself.")
        return 1

    print("Generating data...")
    data = generate()
    password = current_reader_password() or secrets.token_urlsafe(24)
    try:
        # One transaction: if any step fails, the old data stays as it was.
        with psycopg.connect(admin_url, connect_timeout=20) as connection:
            print("Loading tables...")
            with connection.cursor() as cursor:
                load_tables(cursor, data)
                prepare_reader(cursor, connection.info.dbname, password)
        url = reader_url(admin_url, password)
        with psycopg.connect(url, connect_timeout=20) as connection:
            connection.execute("SELECT 1 FROM musteriler LIMIT 1")
    except psycopg.Error as error:
        print(f"Database error: {error}")
        return 1

    set_key(ENV_FILE, "DATABASE_URL", url)
    print(f"Done. Read-only user {READER} is ready and DATABASE_URL was written to .env.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
