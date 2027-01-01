"""Decide whether a query result deserves a chart, and draw it.

The rule is plain code, not a model decision: it is free, predictable and testable.
"""

from datetime import date
from decimal import Decimal

import plotly.graph_objects as go

from bank_assistant.sql_tool import QueryResult, format_value

MIN_ROWS, MAX_BARS = 2, 15
BAR_COLOR, INK, GRID = "#0A6A62", "#17323A", "#D5E0DD"


def _kind(values: list) -> str:
    if any(value is None for value in values):
        return "other"
    if all(isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)
           for value in values):
        return "number"
    if all(isinstance(value, date) for value in values):  # datetime is a date too.
        return "date"
    return "text" if all(isinstance(value, str) for value in values) else "other"


def make_chart(result: QueryResult) -> go.Figure | None:
    """One label or date column with one number column becomes a chart; the rest stays a table."""
    if not MIN_ROWS <= len(result.rows):
        return None
    columns = {name: [row[i] for row in result.rows] for i, name in enumerate(result.columns)}
    if len(columns) != len(result.columns):  # Two columns share a name.
        return None
    kinds = {name: _kind(values) for name, values in columns.items() if not name.endswith("_id")}

    # Amounts in different currencies cannot share an axis. One currency needs no label.
    if "para_birimi" in kinds:
        if len(set(columns["para_birimi"])) > 1:
            return None
        del kinds["para_birimi"]

    labels = [name for name, kind in kinds.items() if kind != "number"]
    numbers = [name for name, kind in kinds.items() if kind == "number"]
    if len(labels) != 1 or len(numbers) != 1 or kinds[labels[0]] == "other":
        return None
    label, number = labels[0], numbers[0]
    values = [float(value) for value in columns[number]]
    texts = [format_value(value, number) for value in columns[number]]

    if kinds[label] == "date":
        return _line(columns[label], values, texts)
    if len(values) > MAX_BARS or len(set(columns[label])) != len(values):
        return None
    return _bars(columns[label], values, texts)


def _bars(names: list[str], values: list[float], texts: list[str]) -> go.Figure:
    figure = go.Figure(go.Bar(
        x=values, y=names, orientation="h", text=texts, textposition="outside",
        cliponaxis=False, marker={"color": BAR_COLOR, "cornerradius": 4}, width=0.62,
        hovertemplate="%{y}: %{text}<extra></extra>",
    ))
    figure.update_yaxes(autorange="reversed", ticks="")  # Keep the order of the query.
    # Every bar carries its value, so the axis would only repeat it.
    figure.update_xaxes(visible=False, range=[min(0, min(values)) * 1.2, max(0, max(values)) * 1.2])
    return _style(figure, height=30 + 36 * len(names))


def _line(days: list[date], values: list[float], texts: list[str]) -> go.Figure:
    points = sorted(zip(days, values, texts))
    figure = go.Figure(go.Scatter(
        x=[p[0] for p in points], y=[p[1] for p in points], text=[p[2] for p in points],
        mode="lines+markers", line={"color": BAR_COLOR, "width": 2}, marker={"size": 8},
        customdata=[format_value(p[0]) for p in points],
        hovertemplate="%{customdata}: %{text}<extra></extra>",
    ))
    figure.update_xaxes(showgrid=False, tickformat="%m.%Y", hoverformat="%d.%m.%Y")
    figure.update_yaxes(gridcolor=GRID, zeroline=False, rangemode="tozero")
    return _style(figure, height=320)


def _style(figure: go.Figure, height: int) -> go.Figure:
    figure.update_layout(
        height=height, margin={"l": 8, "r": 24, "t": 8, "b": 8}, showlegend=False,
        font={"color": INK, "size": 14}, separators=",.",
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
    )
    return figure
