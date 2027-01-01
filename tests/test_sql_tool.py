from datetime import date, datetime
from decimal import Decimal

import pytest

from bank_assistant.config import SQL_MAX_ROWS
from bank_assistant.sql_tool import SqlRejected, format_value, validate_sql


@pytest.mark.parametrize("sql", [
    "DELETE FROM islemler",
    "UPDATE hesaplar SET bakiye = 0",
    "DROP TABLE kartlar",
    "SELECT 1; DROP TABLE kartlar",
    "SELECT * INTO kopya FROM musteriler",
    "WITH silinen AS (DELETE FROM islemler RETURNING *) SELECT * FROM silinen",
    "SELECT * FROM kartlar FOR UPDATE",
    "COPY musteriler TO '/tmp/dosya'",
    "SET statement_timeout = 0",
    "EXPLAIN ANALYZE SELECT 1",
    "SELECT * FROM pg_roles",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM public.musteriler",
    "SELECT * FROM (SELECT * FROM pg_shadow) AS x",
    "WITH pg_roles AS (SELECT * FROM pg_roles) SELECT * FROM pg_roles",
    "SELECT pg_sleep(100)",
    "SELECT set_config('statement_timeout', '0', false)",
    "SELECT lo_create(0)",
    "SELECT query_to_xml('DELETE FROM islemler', true, true, '')",
    "SELECT * FROM dblink('x', 'SELECT 1') AS t(a int)",
    "bu bir sorgu değil",
    "",
])
def test_unsafe_sql_is_rejected(sql):
    with pytest.raises(SqlRejected):
        validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM musteriler",
    "SELECT * FROM bank.musteriler WHERE ad = 'delete'",
    "WITH a AS (SELECT * FROM hesaplar) SELECT count(*) FROM a",
    "SELECT ad FROM musteriler UNION SELECT soyad FROM musteriler",
    "SELECT date_trunc('month', islem_zamani), sum(tutar) FILTER (WHERE yon = 'Giriş') "
    "FROM islemler GROUP BY 1",
    "SELECT extract(year FROM age(DATE '2026-12-31', dogum_tarihi)) FROM musteriler;",
])
def test_ordinary_queries_are_accepted(sql):
    assert validate_sql(sql)


@pytest.mark.parametrize("sql, expected", [
    ("SELECT * FROM islemler", SQL_MAX_ROWS + 1),
    ("SELECT * FROM islemler LIMIT 100000", SQL_MAX_ROWS + 1),
    ("SELECT * FROM islemler LIMIT 50 + 5000", SQL_MAX_ROWS + 1),
    ("SELECT * FROM islemler LIMIT ALL", SQL_MAX_ROWS + 1),
    ("SELECT * FROM islemler FETCH FIRST 900 ROWS ONLY", SQL_MAX_ROWS + 1),
    ("SELECT * FROM islemler LIMIT 5", 5),
])
def test_row_limit_is_always_present(sql, expected):
    assert validate_sql(sql).split()[-2:] == ["LIMIT", str(expected)]


@pytest.mark.parametrize("value, column, expected", [
    (Decimal("2518408.79"), "toplam", "2.518.408,79"),
    (Decimal("71234.5678"), "ortalama", "71.234,57"),
    (Decimal("2026"), "yil", "2026"),
    (88014, "islem_sayisi", "88.014"),
    (100001, "islem_id", "100001"),
    (0, "adet", "0"),
    (None, "x", "yok"),
    (date(2026, 11, 3), "gun", "03.11.2026"),
    (datetime(2026, 11, 1), "ay", "01.11.2026"),
    (datetime(2026, 11, 3, 9, 5), "zaman", "03.11.2026 09:05"),
])
def test_values_are_written_the_turkish_way(value, column, expected):
    assert format_value(value, column) == expected
