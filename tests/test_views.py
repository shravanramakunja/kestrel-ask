import json
from pathlib import Path

import duckdb
import pytest

from agent.db import DB_PATH, build_db

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {
    item["id"]: item
    for item in json.loads(
        (ROOT / "evals" / "expected_answers.json").read_text(encoding="utf-8")
    )
}
TOL = 0.01


@pytest.fixture(scope="module")
def con():
    build_db()
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


def test_q1_total_market_value_2026_09_30(con):
    actual = con.sql(
        """
        SELECT SUM(total_usd)
        FROM daily_values
        WHERE date = DATE '2026-09-30'
        """
    ).fetchone()[0]
    assert actual == pytest.approx(EXPECTED["Q01"]["expected"], abs=TOL)


def test_q2_highest_q3_2026_return(con):
    rows = con.sql(
        """
        SELECT account_id, return_usd
        FROM modified_dietz(DATE '2026-06-30', DATE '2026-09-30')
        ORDER BY return_usd DESC
        """
    ).fetchall()
    assert rows[0][0] == EXPECTED["Q02"]["expected"]
    # Also confirm the return fraction for ACC-3 matches the value in Q25.
    acc3_return = next(return_usd for account, return_usd in rows if account == "ACC-3")
    assert acc3_return == pytest.approx(EXPECTED["Q25"]["expected"]["ACC-3"], abs=TOL)


def test_q3_fees_2026_by_account(con):
    rows = con.sql(
        """
        SELECT account_id, SUM(-cash_effect_usd) AS fees_usd
        FROM ledger
        WHERE type = 'FEE'
          AND date BETWEEN DATE '2026-01-01' AND DATE '2026-12-31'
        GROUP BY account_id
        ORDER BY account_id
        """
    ).fetchall()
    actual = dict(rows)
    expected = EXPECTED["Q03"]["expected"]
    assert set(actual) == set(expected)
    for account in expected:
        assert actual[account] == pytest.approx(expected[account], abs=TOL)


def test_q4_realized_gain_2026(con):
    actual = con.sql(
        """
        SELECT SUM(gain_usd)
        FROM realized_gains
        WHERE date BETWEEN DATE '2026-01-01' AND DATE '2026-12-31'
        """
    ).fetchone()[0]
    assert actual == pytest.approx(EXPECTED["Q04"]["expected"], abs=TOL)


def test_q5_equity_share_2026_06_30(con):
    actual = con.sql(
        """
        SELECT SUM(equity_usd) / SUM(total_usd)
        FROM daily_values
        WHERE date = DATE '2026-06-30'
        """
    ).fetchone()[0]
    assert actual == pytest.approx(EXPECTED["Q05"]["expected"], abs=TOL)


def test_q6_bond_fund_yield_2025_unanswerable(con):
    rows = con.sql(
        "SELECT * FROM dividend_yield(DATE '2025-01-01', DATE '2025-12-31')"
    ).fetchall()
    assert len(rows) == 0
    assert EXPECTED["Q06"]["answerable"] is False


def test_gb1_value_2026_09_30_with_pence_fix(con):
    row = con.sql(
        """
        WITH gb1_units AS (
            SELECT COALESCE(SUM(
                CASE WHEN type = 'BUY' THEN units
                     WHEN type = 'SELL' THEN -units
                     ELSE 0 END
            ), 0) AS units
            FROM ledger
            WHERE security_id = 'GB1'
              AND type IN ('BUY', 'SELL')
              AND date <= DATE '2026-09-30'
        )
        SELECT gb1_units.units * pf.close_local * fx.rate_to_usd,
               gb1_units.units * p.close * fx.rate_to_usd
        FROM gb1_units
        CROSS JOIN prices_fixed pf
        CROSS JOIN prices p
        CROSS JOIN fx_rates fx
        WHERE pf.security_id = 'GB1'
          AND pf.date = DATE '2026-09-30'
          AND p.security_id = 'GB1'
          AND p.date = DATE '2026-09-30'
          AND fx.currency = 'GBP'
          AND fx.date = DATE '2026-09-30'
        """
    ).fetchone()
    corrected, without_fix = row
    assert corrected == pytest.approx(EXPECTED["Q32"]["expected"], abs=TOL)
    assert without_fix == pytest.approx(10679641.56, abs=TOL)
