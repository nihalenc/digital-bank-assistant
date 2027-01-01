"""What the assistant's user may do. Skipped when DATABASE_URL is not configured."""

import psycopg
import pytest

from bank_assistant.config import SQL_MAX_ROWS, load_settings
from bank_assistant.sql_tool import Database, validate_sql

DATABASE_URL = load_settings().database_url
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="DATABASE_URL is not set")


@pytest.fixture
def connection():
    with psycopg.connect(DATABASE_URL, connect_timeout=20) as conn:
        yield conn
        conn.rollback()


def test_reader_sees_all_four_tables(connection):
    for table in ("musteriler", "hesaplar", "kartlar", "islemler"):
        assert connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] > 0


def test_connections_are_read_only_by_default(connection):
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        connection.execute("CREATE TABLE deneme (x integer)")


@pytest.mark.parametrize("statement", [
    "DELETE FROM islemler",
    "UPDATE hesaplar SET bakiye = 0",
    "INSERT INTO musteriler SELECT * FROM musteriler",
    "TRUNCATE islemler",
    "DROP TABLE kartlar",
    "CREATE TABLE bank.deneme (x integer)",
    "CREATE TEMP TABLE deneme (x integer)",
])
def test_writes_are_refused_even_if_read_only_mode_is_turned_off(connection, statement):
    connection.execute("SET TRANSACTION READ WRITE")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        connection.execute(statement)


def test_slow_queries_are_cancelled(connection):
    with pytest.raises(psycopg.errors.QueryCanceled):
        connection.execute("SELECT pg_sleep(30)")


def test_description_contains_comments_values_and_links():
    text = Database(DATABASE_URL).describe()
    assert "segment (text): Müşteri grubu" in text
    assert "'Restoran ve kafe'" in text
    assert "hesaplar tablosuna bağlı" in text
    assert "Yılmaz" not in text  # Personal names are not sent as typical values.


def test_large_results_are_cut_and_marked():
    result = Database(DATABASE_URL).run(validate_sql("SELECT * FROM islemler"))
    assert len(result.rows) == SQL_MAX_ROWS
    assert result.truncated
