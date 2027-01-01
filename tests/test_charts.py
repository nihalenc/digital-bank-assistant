from datetime import datetime
from decimal import Decimal

import pytest

from bank_assistant.charts import make_chart
from bank_assistant.sql_tool import QueryResult


def result(columns, *rows):
    return QueryResult(columns, list(rows), False)


def test_names_and_amounts_become_bars_in_query_order():
    figure = make_chart(result(["kategori", "toplam_tutar"],
                               ("Market", Decimal("2500.50")), ("Giyim", Decimal("900"))))
    bar = figure.data[0]
    assert bar.type == "bar"
    assert list(bar.y) == ["Market", "Giyim"] and list(bar.text) == ["2.500,50", "900"]


def test_months_become_a_line_sorted_by_date():
    figure = make_chart(result(["ay", "adet"], (datetime(2026, 2, 1), 5), (datetime(2026, 1, 1), 3)))
    assert figure.data[0].type == "scatter"
    assert list(figure.data[0].y) == [3, 5]


def test_single_currency_column_does_not_prevent_a_chart():
    assert make_chart(result(["segment", "ortalama", "para_birimi"],
                             ("Genç", 1.0, "TRY"), ("Premium", 2.0, "TRY")))


@pytest.mark.parametrize("table", [
    result(["adet"], (5,)),
    result(["kategori", "toplam"], ("Market", 5)),
    result(["para_birimi", "toplam"], ("TRY", 5), ("USD", 1)),
    result(["ad", "soyad", "bakiye"], ("A", "B", 1), ("C", "D", 2)),
    result(["sehir", "adet"], ("Ankara", 1), ("Ankara", 2)),
    result(["sehir", "adet"], ("Ankara", None), ("Bursa", 2)),
    result(["sehir", "adet"], *((f"Şehir {n}", n) for n in range(30))),
])
def test_other_results_stay_tables(table):
    assert make_chart(table) is None
