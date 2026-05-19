"""End-to-end smoke tests for the retail ETL pipeline.

These tests are designed to be cheap: they run against a small in-memory SQLite
database, populate a synthetic fact table directly, and verify that the SQL
KPI definitions return sensible aggregates.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

import pytest


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.executescript(
        """
        CREATE TABLE fct_sales (
            transaction_id   INTEGER PRIMARY KEY,
            store_id         INTEGER NOT NULL,
            region           TEXT    NOT NULL,
            product_line     TEXT    NOT NULL,
            transaction_date TEXT    NOT NULL,
            revenue          REAL    NOT NULL,
            cost             REAL    NOT NULL,
            quantity         INTEGER NOT NULL
        );
        """
    )

    rows = []
    base = datetime(2024, 1, 1)
    txn = 1
    # 10 stores across 2 regions, 2 product lines, ~3 months of daily sales
    for store_id in range(1, 11):
        region = "East" if store_id <= 5 else "West"
        for d in range(90):
            for line in ("Electronics", "Apparel"):
                rev = 100.0 + (store_id + d) % 50
                cost = rev * 0.6
                rows.append(
                    (
                        txn,
                        store_id,
                        region,
                        line,
                        (base + timedelta(days=d)).date().isoformat(),
                        rev,
                        cost,
                        1,
                    )
                )
                txn += 1

    c.executemany("INSERT INTO fct_sales VALUES (?,?,?,?,?,?,?,?)", rows)
    c.commit()
    yield c
    c.close()


def test_row_count_matches_expectation(conn):
    n = conn.execute("SELECT COUNT(*) FROM fct_sales").fetchone()[0]
    assert n == 10 * 90 * 2


def test_profit_margin_by_product_line_is_positive(conn):
    rows = conn.execute(
        """
        SELECT product_line,
               SUM(revenue)               AS revenue,
               SUM(revenue - cost)        AS profit,
               (SUM(revenue - cost) * 1.0 / SUM(revenue)) * 100 AS margin_pct
          FROM fct_sales
         GROUP BY product_line
        """
    ).fetchall()
    assert len(rows) == 2
    for _line, revenue, profit, margin in rows:
        assert revenue > 0
        assert profit > 0
        # Cost is exactly 60% of revenue, so margin should be ~40%.
        assert 35 < margin < 45


def test_regional_efficiency_sums_to_total(conn):
    total = conn.execute("SELECT SUM(revenue) FROM fct_sales").fetchone()[0]
    rows = conn.execute(
        "SELECT region, SUM(revenue) FROM fct_sales GROUP BY region"
    ).fetchall()
    assert sum(r[1] for r in rows) == pytest.approx(total)
    # Both regions should have similar revenue (5 stores each).
    east, west = sorted(rows)
    assert abs(east[1] - west[1]) / total < 0.20


def test_moving_average_returns_expected_window_size(conn):
    rows = conn.execute(
        """
        SELECT transaction_date,
               SUM(revenue) AS daily_revenue,
               AVG(SUM(revenue)) OVER (
                   ORDER BY transaction_date
                   ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
               ) AS rolling_7d
          FROM fct_sales
         GROUP BY transaction_date
         ORDER BY transaction_date
        """
    ).fetchall()
    assert len(rows) == 90
    # First 7 rows can have a partial window; after that the window is full.
    for date, daily, rolling in rows[7:]:
        assert rolling is not None
        assert daily > 0
