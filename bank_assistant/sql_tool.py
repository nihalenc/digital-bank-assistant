"""Everything between a piece of SQL and its rows: schema, validation, execution.

Nothing here knows about the language model. SQL is treated as untrusted input.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal

import psycopg
import sqlglot
from psycopg import sql as pgsql
from sqlglot import exp

from bank_assistant.config import SQL_MAX_ROWS

SCHEMA = "bank"
TABLES = ("musteriler", "hesaplar", "kartlar", "islemler")
MAX_LISTED_VALUES = 20

# Functions sqlglot does not know by name are refused unless listed here. That
# blocks pg_sleep, set_config, dblink, lo_create and anything added in the future.
EXTRA_FUNCTIONS = {"age"}

FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
    exp.Copy, exp.Command, exp.Set, exp.Into, exp.Lock,
)


class SqlRejected(ValueError):
    """The query breaks a rule and was never sent to the database."""


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool  # True when the row limit cut the result.

    @property
    def is_empty(self) -> bool:
        return all(value is None for row in self.rows for value in row)


def validate_sql(text: str) -> str:
    """Return a safe, formatted version of the query or raise SqlRejected."""
    try:
        statements = [item for item in sqlglot.parse(text, read="postgres") if item]
    except sqlglot.errors.SqlglotError as error:
        raise SqlRejected(f"SQL okunamadı: {str(error).splitlines()[0]}") from error

    if len(statements) != 1:
        raise SqlRejected("Tek bir sorgu yazılmalı.")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.SetOperation)) or tree.find(*FORBIDDEN_NODES):
        raise SqlRejected("Yalnızca SELECT sorgusu çalıştırılabilir.")

    temporary = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    if any(name in TABLES or name.startswith("pg_") for name in temporary):
        raise SqlRejected("WITH ile verilen ad gerçek bir tablo adıyla aynı olamaz.")
    for table in tree.find_all(exp.Table):
        if isinstance(table.this, exp.Func):  # Such as generate_series(...) in FROM.
            continue
        name, schema = table.name.lower(), table.db.lower()
        known = name in TABLES and schema in ("", SCHEMA)
        if not known and not (name in temporary and not schema):
            raise SqlRejected(f"'{table.name}' tablosu kullanılamaz. Tablolar: {', '.join(TABLES)}.")

    for function in tree.find_all(exp.Anonymous):
        if function.name.lower() not in EXTRA_FUNCTIONS:
            raise SqlRejected(f"'{function.name}' fonksiyonuna izin yok.")

    # One row more than allowed, to notice that the result was cut.
    limit = tree.args.get("limit")
    value = limit.expression if isinstance(limit, exp.Limit) else None
    small = isinstance(value, exp.Literal) and value.is_int and int(value.name) <= SQL_MAX_ROWS
    if not small:
        tree = tree.limit(SQL_MAX_ROWS + 1)
    # Run the text rebuilt from the checked tree, not the original text.
    return tree.sql(dialect="postgres", pretty=True)


class Database:
    """Read-only access with the assistant's own database user."""

    def __init__(self, url: str):
        self.url = url
        self._description: str | None = None

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self.url, connect_timeout=20)

    def run(self, safe_sql: str) -> QueryResult:
        """Run a query that validate_sql returned."""
        with self._connect() as connection:
            cursor = connection.execute(safe_sql)
            rows = cursor.fetchmany(SQL_MAX_ROWS + 1)
            columns = [column.name for column in cursor.description]
        return QueryResult(columns, rows[:SQL_MAX_ROWS], len(rows) > SQL_MAX_ROWS)

    def describe(self) -> str:
        """Tables, columns, comments and typical values, as text for the model.

        Read from the database itself, so it cannot drift from the real tables.
        """
        if self._description is None:
            with self._connect() as connection:
                self._description = "\n\n".join(
                    self._describe_table(connection, table) for table in TABLES
                )
        return self._description

    def _describe_table(self, connection: psycopg.Connection, table: str) -> str:
        comment = connection.execute(
            "SELECT obj_description(%s::regclass)", [f"{SCHEMA}.{table}"]
        ).fetchone()[0]
        columns = connection.execute(
            """
            SELECT a.attname, format_type(a.atttypid, a.atttypmod),
                   col_description(a.attrelid, a.attnum),
                   (SELECT c.confrelid::regclass::text FROM pg_constraint c
                     WHERE c.conrelid = a.attrelid AND c.contype = 'f' AND c.conkey = ARRAY[a.attnum])
              FROM pg_attribute a
             WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped
             ORDER BY a.attnum
            """,
            [f"{SCHEMA}.{table}"],
        ).fetchall()
        lines = [f"TABLO {table}: {comment}"]
        for name, kind, note, parent in columns:
            line = f"- {name} ({kind}"
            line += f", {parent.split('.')[-1]} tablosuna bağlı)" if parent else ")"
            if note:
                line += f": {note}"
            if kind == "text":
                line += self._typical_values(connection, table, name)
            lines.append(line)
        return "\n".join(lines)

    @staticmethod
    def _typical_values(connection: psycopg.Connection, table: str, column: str) -> str:
        """List all values of columns such as segment; skip columns such as names."""
        query = pgsql.SQL(
            "SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL ORDER BY 1 LIMIT {limit}"
        ).format(
            column=pgsql.Identifier(column), table=pgsql.Identifier(SCHEMA, table),
            limit=pgsql.Literal(MAX_LISTED_VALUES + 1),
        )
        values = [row[0] for row in connection.execute(query)]
        if len(values) > MAX_LISTED_VALUES:
            return ""
        return " Değerler: " + ", ".join(f"'{value}'" for value in values) + "."


def format_value(value: object, column: str = "") -> str:
    """Write a value the Turkish way: 2518408.79 becomes 2.518.408,79."""
    if value is None:
        return "yok"
    if isinstance(value, bool):
        return "evet" if value else "hayır"
    if isinstance(value, datetime):
        return f"{value:%d.%m.%Y}" if value.time() == time() else f"{value:%d.%m.%Y %H:%M}"
    if isinstance(value, date):
        return f"{value:%d.%m.%Y}"
    if isinstance(value, Decimal) and value == value.to_integral() and value.as_tuple().exponent >= 0:
        value = int(value)  # EXTRACT(year ...) returns 2026 as a decimal.
    if isinstance(value, int):
        # Years and record numbers must not become 2.026 or 100.001.
        plain = abs(value) < 10_000 or column.endswith("_id")
        return str(value) if plain else f"{value:,}".replace(",", ".")
    if isinstance(value, (Decimal, float)):
        return f"{value:,.2f}".translate(str.maketrans(",.", ".,"))
    return str(value)


def format_rows(result: QueryResult) -> str:
    """The result as a small text table with ready-to-read numbers."""
    lines = [" | ".join(result.columns)]
    lines += [
        " | ".join(format_value(value, name) for name, value in zip(result.columns, row))
        for row in result.rows
    ]
    return "\n".join(lines)
