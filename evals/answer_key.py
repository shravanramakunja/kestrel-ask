"""Independent answer key for Kestrel "Ask My Portfolio" (Phase 1).

Computes expected answers from data/*.csv with plain Python and DuckDB, with no
LLM involvement. Writes evals/expected_answers.json and verifies the six
required answers with two independent implementations (SQL + Python loop).

Definitions / assumptions (shared with agent views in Phase 2)
--------------------------------------------------------------
BASE_CURRENCY = "USD"                 All reported USD totals are converted to USD.
FX_CONVENTION = "rate_to_usd"         USD value of one unit of currency on a date;
                                      if a date has no rate, use the latest earlier date.
MARKET_VALUE = securities + cash      units * close * FX + local cash * FX, using all
                                      transactions up to and including the valuation date.
GB1_PRICE = close / 100               GB1 is quoted in pence; divide its close by 100
                                      everywhere a GB1 price is used. All other securities
                                      quote in their currency directly.
CASH_DIRECTIONS = INFLOW: DEPOSIT, SELL, DIVIDEND, INTEREST;
                  OUTFLOW: BUY, WITHDRAWAL, FEE. Amounts in the CSV are always positive.
REALIZED_GAIN = proceeds - avg_cost   Average cost per account+security, recomputed after
                                      each BUY; sells do not change the average. Fees are
                                      not part of cost. Computed in local currency and
                                      converted to USD at the sale date's FX rate.
UNREALIZED_GAIN = MV_units - cost     Market value of units still held minus their average
                                      cost, converted to USD at the valuation date's FX.
RETURN = Modified Dietz (USD)         On total account value (securities + cash). External
                                      flows are DEPOSIT (+amount) and WITHDRAWAL (-amount),
                                      converted to USD at each flow's own date FX. Start
                                      value = close of the day before the period; end value =
                                      close of the last day. D = days from start to end;
                                      w_i = (D - d_i) / D. Dividends, interest and fees
                                      count as performance, not flows. Local-currency return
                                      is also reported as a side note for EUR/GBP accounts.
EQUITY_SHARE = equity MV / total MV   Total market value includes cash. The share excluding
                                      cash uses securities market value as the denominator.
DIVIDEND_YIELD = dividends / avg MV  Dividends received in the period (converted to USD at
                                      payment-date FX) divided by the average of month-end
                                      holding market values (USD at each month-end FX) from
                                      the first to the last month-end in the period. The
                                      2026 figure is year-to-date (Jan-Nov) and is NOT
                                      annualized; pre-purchase month-ends count as zero.
BOND_FUNDS = USBF, EUBF              Reported separately; "bond" asset class is both funds.
FLAGGED_TXN = T0127                  31.47 CHF fee in ACC-3 (a EUR account). fx_rates has no
                                      CHF rate. Excluded from all USD/local totals and
                                      reported separately as a flagged item.
DATA_RANGE = 2026-01-02 to 2026-11-30, business days only. No 2025 data.
"""

from __future__ import annotations

import bisect
import csv
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

import duckdb

# ---------------------------------------------------------------------------
# Commented constants / definitions
# ---------------------------------------------------------------------------
BASE_CURRENCY = "USD"
GB1_ID = "GB1"
GB1_PRICE_DIVISOR = 100.0  # GB1 prices are quoted in pence: GBP price = close / 100

INFLOW_TYPES = {"DEPOSIT", "SELL", "DIVIDEND", "INTEREST"}
OUTFLOW_TYPES = {"BUY", "WITHDRAWAL", "FEE"}
EXTERNAL_FLOW_TYPES = {"DEPOSIT", "WITHDRAWAL"}

EQUITY_CLASS = "equity"
BOND_CLASS = "bond"
BOND_FUNDS = ("USBF", "EUBF")

FLAGGED_TXN_ID = "T0127"  # 31.47 CHF fee in ACC-3; no CHF FX rate
FLAGGED_CURRENCY = "CHF"
EXCLUDED_TXN_IDS = {FLAGGED_TXN_ID}

DATA_START = "2026-01-02"
DATA_END = "2026-11-30"
PERIOD_2026_START = DATA_START
PERIOD_2026_END = DATA_END
Q3_START = "2026-06-30"  # close of the day before Q3 (valuation start)
Q3_END = "2026-09-30"

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_PATH = Path(__file__).resolve().parent / "expected_answers.json"


def money(x: float) -> float:
    """Round USD amounts to cents, normalising negative zero."""
    v = round(float(x), 2)
    return 0.0 if abs(v) < 0.005 else v


def ratio(x: float) -> float:
    """Round dimensionless ratios/returns to 6 decimal places."""
    v = round(float(x), 6)
    return 0.0 if abs(v) < 0.5e-6 else v


def days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


class PortfolioData:
    """Plain-Python view of the five CSVs."""

    def __init__(self, data_dir: Path):
        self.accounts = {}
        for row in self._read("accounts.csv"):
            self.accounts[row["account_id"]] = {
                "owner": row["owner"],
                "account_type": row["account_type"],
                "currency": row["currency"],
            }

        self.securities = {}
        for row in self._read("securities.csv"):
            self.securities[row["security_id"]] = {
                "name": row["name"],
                "asset_class": row["asset_class"],
                "currency": row["currency"],
            }

        self.txns = []
        for row in self._read("transactions.csv"):
            self.txns.append(
                {
                    "txn_id": row["txn_id"],
                    "date": row["date"],
                    "account_id": row["account_id"],
                    "type": row["type"],
                    "security_id": row["security_id"] or None,
                    "units": float(row["units"]) if row["units"] else None,
                    "amount": float(row["amount"]),
                    "currency": row["currency"],
                }
            )
        self.txns.sort(key=lambda t: (t["date"], t["txn_id"]))
        self.active_txns = [
            t for t in self.txns if t["txn_id"] not in EXCLUDED_TXN_IDS
        ]

        self.prices = {}
        self.price_dates = sorted({row["date"] for row in self._read("prices.csv")})
        for row in self._read("prices.csv"):
            self.prices[(row["security_id"], row["date"])] = float(row["close"])

        self.fx = {}
        fx_dates = defaultdict(list)
        for row in self._read("fx_rates.csv"):
            key = (row["currency"], row["date"])
            self.fx[key] = float(row["rate_to_usd"])
            fx_dates[row["currency"]].append(row["date"])
        self.fx_dates = {ccy: sorted(ds) for ccy, ds in fx_dates.items()}

    @staticmethod
    def _read(name: str):
        with open(DATA_DIR / name, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    # -- market data lookups -------------------------------------------------
    def fx_rate(self, currency: str, as_of: str) -> float:
        """rate_to_usd on as_of, else the latest earlier date."""
        if (currency, as_of) in self.fx:
            return self.fx[(currency, as_of)]
        dates = self.fx_dates.get(currency, [])
        idx = bisect.bisect_right(dates, as_of) - 1
        if idx < 0:
            raise ValueError(f"No FX rate for {currency} on or before {as_of}")
        return self.fx[(currency, dates[idx])]

    def raw_close(self, security_id: str, as_of: str) -> float:
        return self.prices[(security_id, as_of)]

    def close(self, security_id: str, as_of: str) -> float:
        """Closing price in the security's currency (GB1 corrected from pence)."""
        raw = self.raw_close(security_id, as_of)
        return raw / GB1_PRICE_DIVISOR if security_id == GB1_ID else raw

    # -- positions / cash ----------------------------------------------------
    def holdings_on(self, as_of: str):
        """{(account, security): [units, avg_cost_local]} as of as_of inclusive."""
        holdings = {}
        for t in self.active_txns:
            if t["date"] > as_of:
                break
            if t["type"] not in ("BUY", "SELL"):
                continue
            key = (t["account_id"], t["security_id"])
            units, avg = holdings.get(key, (0.0, 0.0))
            if t["type"] == "BUY":
                new_units = units + t["units"]
                new_avg = (units * avg + t["amount"]) / new_units
                holdings[key] = [new_units, new_avg]
            else:
                holdings[key] = [units - t["units"], avg]
        return holdings

    def cash_local_on(self, as_of: str):
        """{account: cash_in_account_currency} as of as_of inclusive (T0127 excluded)."""
        balances = {acct: 0.0 for acct in self.accounts}
        for t in self.active_txns:
            if t["date"] > as_of:
                break
            if t["type"] in INFLOW_TYPES:
                sign = 1.0
            elif t["type"] in OUTFLOW_TYPES:
                sign = -1.0
            else:
                raise ValueError(f"Unknown transaction type {t['type']}")
            balances[t["account_id"]] += sign * t["amount"]
        return balances

    def security_value_usd(self, security_id: str, as_of: str) -> float:
        holdings = self.holdings_on(as_of)
        units = sum(
            u
            for (_acct, sec), (u, _avg) in holdings.items()
            if sec == security_id
        )
        if units <= 0:
            return 0.0
        return (
            units
            * self.close(security_id, as_of)
            * self.fx_rate(self.securities[security_id]["currency"], as_of)
        )

    def securities_value_usd(
        self, as_of: str, account_id: str | None = None, asset_class: str | None = None
    ) -> float:
        holdings = self.holdings_on(as_of)
        total = 0.0
        for (acct, sec), (units, _avg) in holdings.items():
            if units <= 0:
                continue
            if account_id is not None and acct != account_id:
                continue
            if asset_class is not None and self.securities[sec]["asset_class"] != asset_class:
                continue
            total += (
                units
                * self.close(sec, as_of)
                * self.fx_rate(self.securities[sec]["currency"], as_of)
            )
        return total

    def securities_value_local(self, account_id: str, as_of: str) -> float:
        holdings = self.holdings_on(as_of)
        total = 0.0
        for (acct, sec), (units, _avg) in holdings.items():
            if acct != account_id or units <= 0:
                continue
            total += units * self.close(sec, as_of)
        return total

    def cash_value_usd(self, as_of: str, account_id: str | None = None) -> float:
        balances = self.cash_local_on(as_of)
        total = 0.0
        for acct, cash in balances.items():
            if account_id is not None and acct != account_id:
                continue
            total += cash * self.fx_rate(self.accounts[acct]["currency"], as_of)
        return total

    def total_value_usd(self, as_of: str, account_id: str | None = None) -> float:
        return self.securities_value_usd(as_of, account_id) + self.cash_value_usd(
            as_of, account_id
        )

    def total_value_local(self, account_id: str, as_of: str) -> float:
        return self.securities_value_local(account_id, as_of) + self.cash_local_on(as_of)[
            account_id
        ]

    def market_value_by_account_usd(self, as_of: str):
        return {
            acct: self.total_value_usd(as_of, acct) for acct in sorted(self.accounts)
        }

    # -- realized / unrealized gains ----------------------------------------
    def realized_gain_rows(self):
        """Realized gain per SELL transaction (average cost, fees excluded)."""
        holdings = {}
        rows = []
        for t in self.active_txns:
            if t["type"] not in ("BUY", "SELL"):
                continue
            key = (t["account_id"], t["security_id"])
            units, avg = holdings.get(key, (0.0, 0.0))
            if t["type"] == "BUY":
                new_units = units + t["units"]
                new_avg = (units * avg + t["amount"]) / new_units
                holdings[key] = [new_units, new_avg]
            else:
                gain_local = t["amount"] - t["units"] * avg
                gain_usd = gain_local * self.fx_rate(t["currency"], t["date"])
                rows.append(
                    {
                        "txn_id": t["txn_id"],
                        "date": t["date"],
                        "account_id": t["account_id"],
                        "security_id": t["security_id"],
                        "units_sold": t["units"],
                        "proceeds_local": t["amount"],
                        "avg_cost_local": avg,
                        "gain_local": gain_local,
                        "gain_usd": gain_usd,
                    }
                )
                holdings[key] = [units - t["units"], avg]
        return rows

    def realized_gain_by_account_2026(self):
        out = {acct: 0.0 for acct in self.accounts}
        for row in self.realized_gain_rows():
            if row["date"][:4] == "2026":
                out[row["account_id"]] += row["gain_usd"]
        return out

    def unrealized_gain_usd(self, as_of: str):
        holdings = self.holdings_on(as_of)
        total = 0.0
        for (_acct, sec), (units, avg) in holdings.items():
            if units <= 0:
                continue
            local_mv = units * self.close(sec, as_of)
            local_cost = units * avg
            total += (
                local_mv - local_cost
            ) * self.fx_rate(self.securities[sec]["currency"], as_of)
        return total

    # -- income / fees / flows ----------------------------------------------
    def income_by_account_2026(self, kind: str):
        out = {acct: 0.0 for acct in self.accounts}
        for t in self.active_txns:
            if t["type"] != kind or t["date"][:4] != "2026":
                continue
            out[t["account_id"]] += t["amount"] * self.fx_rate(t["currency"], t["date"])
        return out

    def fees_by_account_2026(self):
        out = {acct: 0.0 for acct in self.accounts}
        for t in self.active_txns:
            if t["type"] != "FEE" or t["date"][:4] != "2026":
                continue
            out[t["account_id"]] += t["amount"] * self.fx_rate(t["currency"], t["date"])
        return out

    def external_flow_totals_2026(self):
        deposits = 0.0
        withdrawals = 0.0
        for t in self.active_txns:
            if t["type"] not in EXTERNAL_FLOW_TYPES or t["date"][:4] != "2026":
                continue
            usd = t["amount"] * self.fx_rate(t["currency"], t["date"])
            if t["type"] == "DEPOSIT":
                deposits += usd
            else:
                withdrawals += usd
        return deposits, withdrawals, deposits - withdrawals

    # -- Modified Dietz ------------------------------------------------------
    def modified_dietz(
        self,
        start: str,
        end: str,
        account_id: str | None = None,
        local: bool = False,
    ):
        if local and account_id is None:
            raise ValueError("local return requires a single account_id")
        if local:
            v_start = self.total_value_local(account_id, start)
            v_end = self.total_value_local(account_id, end)
        else:
            v_start = self.total_value_usd(start, account_id)
            v_end = self.total_value_usd(end, account_id)

        period_days = days_between(start, end)
        flows = []
        for t in self.active_txns:
            if t["type"] not in EXTERNAL_FLOW_TYPES:
                continue
            if not (start < t["date"] <= end):
                continue
            if account_id is not None and t["account_id"] != account_id:
                continue
            signed = t["amount"] if t["type"] == "DEPOSIT" else -t["amount"]
            if local:
                flow_value = signed  # account currency; T0127 (CHF) is a FEE, not a flow
            else:
                flow_value = signed * self.fx_rate(t["currency"], t["date"])
            flows.append((t["date"], flow_value))

        total_flow = sum(f for _d, f in flows)
        weighted_flow = sum(
            (period_days - days_between(start, d)) / period_days * f for d, f in flows
        )
        denominator = v_start + weighted_flow
        ret = (v_end - v_start - total_flow) / denominator
        return ret, {
            "v_start": v_start,
            "v_end": v_end,
            "period_days": period_days,
            "flows": flows,
            "total_flow": total_flow,
            "weighted_flow": weighted_flow,
            "return": ret,
        }

    # -- dividend yield ------------------------------------------------------
    def month_end_dates(self, start: str, end: str):
        dates_in_period = [d for d in self.price_dates if start <= d <= end]
        months = sorted({d[:7] for d in dates_in_period})
        return [max(d for d in dates_in_period if d[:7] == ym) for ym in months]

    def dividend_yield_2026(self, security_id: str):
        period_start, period_end = PERIOD_2026_START, PERIOD_2026_END
        sec_ccy = self.securities[security_id]["currency"]

        div_usd = 0.0
        div_local = 0.0
        for t in self.active_txns:
            if (
                t["type"] == "DIVIDEND"
                and t["security_id"] == security_id
                and period_start <= t["date"] <= period_end
            ):
                div_local += t["amount"]
                div_usd += t["amount"] * self.fx_rate(t["currency"], t["date"])

        month_ends = self.month_end_dates(period_start, period_end)
        mv_usd = []
        mv_local = []
        for d in month_ends:
            holdings = self.holdings_on(d)
            units = sum(
                u for (_acct, sec), (u, _avg) in holdings.items() if sec == security_id
            )
            local_value = units * self.close(security_id, d)
            mv_local.append(local_value)
            mv_usd.append(local_value * self.fx_rate(sec_ccy, d))

        avg_mv_usd = sum(mv_usd) / len(mv_usd)
        avg_mv_local = sum(mv_local) / len(mv_local)
        return div_usd / avg_mv_usd, {
            "dividends_usd": div_usd,
            "dividends_local": div_local,
            "month_ends": month_ends,
            "month_end_values_usd": mv_usd,
            "average_mv_usd": avg_mv_usd,
            "average_mv_local": avg_mv_local,
            "yield_local": div_local / avg_mv_local,
        }

    # -- T0127 detail --------------------------------------------------------
    def acc3_fee_detail(self):
        raw = [
            t
            for t in self.txns
            if t["type"] == "FEE"
            and t["account_id"] == "ACC-3"
            and t["date"][:4] == "2026"
        ]
        eur = [t for t in raw if t["currency"] != FLAGGED_CURRENCY]
        chf = [t for t in raw if t["currency"] == FLAGGED_CURRENCY]
        eur_local = sum(t["amount"] for t in eur)
        eur_usd = sum(t["amount"] * self.fx_rate("EUR", t["date"]) for t in eur)
        chf_local = sum(t["amount"] for t in chf)
        return {
            "without_t0127": {
                "local_eur": money(eur_local),
                "usd": money(eur_usd),
            },
            "with_t0127": {
                "local": {"EUR": money(eur_local), "CHF": money(chf_local)},
                "usd": None,
                "usd_note": (
                    "Cannot convert 31.47 CHF: fx_rates.csv has no CHF rate. "
                    f"USD total excluding T0127 is {money(eur_usd):.2f}; T0127 is flagged."
                ),
            },
        }


# ---------------------------------------------------------------------------
# SQL verification
# ---------------------------------------------------------------------------
def sql_conn(data_dir: Path):
    con = duckdb.connect()
    for name in ("accounts", "securities", "transactions", "prices", "fx_rates"):
        con.read_csv(str(data_dir / f"{name}.csv")).create_view(name)
    return con


def sql_total_market_value(con, date_str: str) -> float:
    q = f"""
    WITH units AS (
        SELECT account_id, security_id,
               SUM(CASE WHEN type = 'BUY' THEN units
                        WHEN type = 'SELL' THEN -units ELSE 0 END) AS units
        FROM transactions
        WHERE date <= DATE '{date_str}' AND type IN ('BUY', 'SELL')
        GROUP BY 1, 2
    ),
    sec_mv AS (
        SELECT SUM(u.units
                   * CASE WHEN u.security_id = 'GB1' THEN p.close / 100.0 ELSE p.close END
                   * fx.rate_to_usd) AS mv
        FROM units u
        JOIN prices p ON p.security_id = u.security_id AND p.date = DATE '{date_str}'
        JOIN securities s ON s.security_id = u.security_id
        JOIN fx_rates fx ON fx.currency = s.currency AND fx.date = DATE '{date_str}'
        WHERE u.units > 0
    ),
    cash_ledger AS (
        SELECT account_id,
               SUM(CASE WHEN type IN ('DEPOSIT', 'SELL', 'DIVIDEND', 'INTEREST')
                        THEN amount ELSE -amount END) AS cash
        FROM transactions
        WHERE date <= DATE '{date_str}' AND txn_id <> 'T0127'
        GROUP BY 1
    ),
    cash_mv AS (
        SELECT SUM(c.cash * fx.rate_to_usd) AS mv
        FROM cash_ledger c
        JOIN accounts a ON a.account_id = c.account_id
        JOIN fx_rates fx ON fx.currency = a.currency AND fx.date = DATE '{date_str}'
    )
    SELECT sec_mv.mv + cash_mv.mv FROM sec_mv, cash_mv
    """
    return con.sql(q).fetchone()[0]


def sql_q3_returns(con):
    q = """
    WITH units0 AS (
        SELECT account_id, security_id,
               SUM(CASE WHEN type = 'BUY' THEN units
                        WHEN type = 'SELL' THEN -units ELSE 0 END) AS units
        FROM transactions
        WHERE date <= DATE '2026-06-30' AND type IN ('BUY', 'SELL')
        GROUP BY 1, 2
    ),
    units1 AS (
        SELECT account_id, security_id,
               SUM(CASE WHEN type = 'BUY' THEN units
                        WHEN type = 'SELL' THEN -units ELSE 0 END) AS units
        FROM transactions
        WHERE date <= DATE '2026-09-30' AND type IN ('BUY', 'SELL')
        GROUP BY 1, 2
    ),
    sec0 AS (
        SELECT u.account_id,
               SUM(u.units
                   * CASE WHEN u.security_id = 'GB1' THEN p.close / 100.0 ELSE p.close END
                   * fx.rate_to_usd) AS mv
        FROM units0 u
        JOIN prices p ON p.security_id = u.security_id AND p.date = DATE '2026-06-30'
        JOIN securities s ON s.security_id = u.security_id
        JOIN fx_rates fx ON fx.currency = s.currency AND fx.date = DATE '2026-06-30'
        WHERE u.units > 0
        GROUP BY 1
    ),
    sec1 AS (
        SELECT u.account_id,
               SUM(u.units
                   * CASE WHEN u.security_id = 'GB1' THEN p.close / 100.0 ELSE p.close END
                   * fx.rate_to_usd) AS mv
        FROM units1 u
        JOIN prices p ON p.security_id = u.security_id AND p.date = DATE '2026-09-30'
        JOIN securities s ON s.security_id = u.security_id
        JOIN fx_rates fx ON fx.currency = s.currency AND fx.date = DATE '2026-09-30'
        WHERE u.units > 0
        GROUP BY 1
    ),
    cash0 AS (
        SELECT account_id,
               SUM(CASE WHEN type IN ('DEPOSIT', 'SELL', 'DIVIDEND', 'INTEREST')
                        THEN amount ELSE -amount END) AS cash
        FROM transactions
        WHERE date <= DATE '2026-06-30' AND txn_id <> 'T0127'
        GROUP BY 1
    ),
    cash1 AS (
        SELECT account_id,
               SUM(CASE WHEN type IN ('DEPOSIT', 'SELL', 'DIVIDEND', 'INTEREST')
                        THEN amount ELSE -amount END) AS cash
        FROM transactions
        WHERE date <= DATE '2026-09-30' AND txn_id <> 'T0127'
        GROUP BY 1
    ),
    mv0 AS (
        SELECT a.account_id,
               COALESCE(sec0.mv, 0) + COALESCE(cash0.cash, 0) * fx.rate_to_usd AS mv
        FROM accounts a
        LEFT JOIN sec0 ON sec0.account_id = a.account_id
        LEFT JOIN cash0 ON cash0.account_id = a.account_id
        JOIN fx_rates fx ON fx.currency = a.currency AND fx.date = DATE '2026-06-30'
    ),
    mv1 AS (
        SELECT a.account_id,
               COALESCE(sec1.mv, 0) + COALESCE(cash1.cash, 0) * fx.rate_to_usd AS mv
        FROM accounts a
        LEFT JOIN sec1 ON sec1.account_id = a.account_id
        LEFT JOIN cash1 ON cash1.account_id = a.account_id
        JOIN fx_rates fx ON fx.currency = a.currency AND fx.date = DATE '2026-09-30'
    ),
    flows AS (
        SELECT t.account_id, t.date,
               CASE WHEN t.type = 'DEPOSIT' THEN t.amount ELSE -t.amount END
                   * fx.rate_to_usd AS flow_usd
        FROM transactions t
        JOIN fx_rates fx ON fx.currency = t.currency AND fx.date = t.date
        WHERE t.type IN ('DEPOSIT', 'WITHDRAWAL')
          AND t.date > DATE '2026-06-30' AND t.date <= DATE '2026-09-30'
    ),
    agg AS (
        SELECT account_id,
               SUM(flow_usd) AS f,
               SUM(flow_usd * (DATE '2026-09-30' - DATE '2026-06-30'
                               - (date - DATE '2026-06-30'))
                   / (DATE '2026-09-30' - DATE '2026-06-30')) AS wf
        FROM flows GROUP BY 1
    )
    SELECT mv0.account_id, mv0.mv, mv1.mv, COALESCE(agg.f, 0), COALESCE(agg.wf, 0),
           (mv1.mv - mv0.mv - COALESCE(agg.f, 0))
           / (mv0.mv + COALESCE(agg.wf, 0)) AS ret
    FROM mv0
    JOIN mv1 ON mv0.account_id = mv1.account_id
    LEFT JOIN agg ON agg.account_id = mv0.account_id
    ORDER BY ret DESC
    """
    rows = con.sql(q).fetchall()
    returns = {r[0]: r[5] for r in rows}
    return rows[0][0], returns


def sql_fees_by_account_2026(con):
    q = """
    SELECT t.account_id, SUM(t.amount * fx.rate_to_usd) AS usd
    FROM transactions t
    JOIN fx_rates fx ON fx.currency = t.currency AND fx.date = t.date
    WHERE t.type = 'FEE' AND YEAR(t.date) = 2026 AND t.txn_id <> 'T0127'
    GROUP BY 1 ORDER BY 1
    """
    return {r[0]: r[1] for r in con.sql(q).fetchall()}


def sql_realized_gain_all_sales_2026(con) -> float:
    q = """
    WITH sell_buys AS (
        SELECT s.txn_id, s.date, s.currency, s.units AS sell_units, s.amount AS proceeds,
               SUM(b.amount) AS buy_cost, SUM(b.units) AS buy_units
        FROM transactions s
        JOIN transactions b
          ON b.account_id = s.account_id
         AND b.security_id = s.security_id
         AND b.type = 'BUY'
         AND b.date <= s.date
        WHERE s.type = 'SELL' AND YEAR(s.date) = 2026
        GROUP BY s.txn_id, s.date, s.currency, s.units, s.amount
    )
    SELECT SUM((sb.proceeds - sb.sell_units * sb.buy_cost / sb.buy_units) * fx.rate_to_usd)
    FROM sell_buys sb
    JOIN fx_rates fx ON fx.currency = sb.currency AND fx.date = sb.date
    """
    return con.sql(q).fetchone()[0]


def sql_equity_share_including_cash(con, date_str: str) -> float:
    q = f"""
    WITH units AS (
        SELECT account_id, security_id,
               SUM(CASE WHEN type = 'BUY' THEN units
                        WHEN type = 'SELL' THEN -units ELSE 0 END) AS units
        FROM transactions
        WHERE date <= DATE '{date_str}' AND type IN ('BUY', 'SELL')
        GROUP BY 1, 2
    ),
    sec_mv AS (
        SELECT s.asset_class,
               SUM(u.units
                   * CASE WHEN u.security_id = 'GB1' THEN p.close / 100.0 ELSE p.close END
                   * fx.rate_to_usd) AS mv
        FROM units u
        JOIN prices p ON p.security_id = u.security_id AND p.date = DATE '{date_str}'
        JOIN securities s ON s.security_id = u.security_id
        JOIN fx_rates fx ON fx.currency = s.currency AND fx.date = DATE '{date_str}'
        WHERE u.units > 0
        GROUP BY 1
    ),
    cash_ledger AS (
        SELECT account_id,
               SUM(CASE WHEN type IN ('DEPOSIT', 'SELL', 'DIVIDEND', 'INTEREST')
                        THEN amount ELSE -amount END) AS cash
        FROM transactions
        WHERE date <= DATE '{date_str}' AND txn_id <> 'T0127'
        GROUP BY 1
    ),
    cash_mv AS (
        SELECT SUM(c.cash * fx.rate_to_usd) AS mv
        FROM cash_ledger c
        JOIN accounts a ON a.account_id = c.account_id
        JOIN fx_rates fx ON fx.currency = a.currency AND fx.date = DATE '{date_str}'
    )
    SELECT (SELECT mv FROM sec_mv WHERE asset_class = 'equity')
           / ((SELECT SUM(mv) FROM sec_mv) + (SELECT mv FROM cash_mv))
    """
    return con.sql(q).fetchone()[0]


def verify_data_facts(data: PortfolioData):
    """Assert the Step 1 facts before computing answers."""
    assert all(t["amount"] > 0 for t in data.txns), "amounts must be positive"
    # check running minimum for every transaction date
    min_balance = {acct: float("inf") for acct in data.accounts}
    running = {acct: 0.0 for acct in data.accounts}
    for t in data.active_txns:
        sign = 1.0 if t["type"] in INFLOW_TYPES else -1.0
        running[t["account_id"]] += sign * t["amount"]
        min_balance[t["account_id"]] = min(min_balance[t["account_id"]], running[t["account_id"]])
    assert all(v >= 0 for v in min_balance.values()), f"negative cash: {min_balance}"

    for t in data.active_txns:
        if t["type"] in ("BUY", "SELL"):
            price = data.close(t["security_id"], t["date"])
            expected = t["units"] * price
            assert abs(t["amount"] - expected) <= 0.02, (
                f"BUY/SELL amount mismatch {t['txn_id']}: {t['amount']} vs {expected}"
            )
    for t in data.txns:
        if t["currency"] != data.accounts[t["account_id"]]["currency"]:
            assert t["txn_id"] == FLAGGED_TXN_ID, f"unexpected currency mismatch {t['txn_id']}"
    assert FLAGGED_CURRENCY not in data.fx_dates, "CHF rate unexpectedly present"
    assert data.price_dates[0] == DATA_START and data.price_dates[-1] == DATA_END
    assert data.price_dates == sorted(data.fx_dates[BASE_CURRENCY])


# ---------------------------------------------------------------------------
# Build the question bank
# ---------------------------------------------------------------------------
def build_questions(data: PortfolioData):
    qs = []

    def add(
        qid,
        question,
        category,
        answerable,
        expected,
        unit,
        note,
        reason=None,
    ):
        entry = {
            "id": qid,
            "question": question,
            "category": category,
            "answerable": answerable,
            "expected": expected,
            "unit": unit,
            "note": note,
        }
        if not answerable:
            entry["reason"] = reason
        qs.append(entry)

    # --- Required Q1: total market value on 2026-09-30 ---------------------
    total_sep30 = data.total_value_usd(Q3_END)
    mv_by_acct_sep30 = data.market_value_by_account_usd(Q3_END)
    add(
        "Q01",
        "What is the total market value of all accounts in USD on 2026-09-30?",
        "valuation",
        True,
        money(total_sep30),
        "USD",
        "Securities (units x adjusted close x FX) plus each account's cash balance "
        "(x FX), all transactions up to and including 2026-09-30. T0127 (CHF fee) excluded "
        "from all USD totals. GB1 close divided by 100. Values include cash.",
    )

    # --- Required Q2: highest Q3 2026 Modified Dietz return ---------------
    q3_returns_usd = {}
    q3_returns_local = {}
    for acct in sorted(data.accounts):
        q3_returns_usd[acct], _ = data.modified_dietz(Q3_START, Q3_END, acct)
        q3_returns_local[acct], _ = data.modified_dietz(
            Q3_START, Q3_END, acct, local=True
        )
    best_acct = max(q3_returns_usd, key=q3_returns_usd.get)
    add(
        "Q02",
        "Which account had the highest Q3 2026 return, excluding deposits and withdrawals?",
        "returns",
        True,
        best_acct,
        "account_id",
        "Modified Dietz return in USD on total account value (securities + cash), "
        f"start value at 2026-06-30 close, end at 2026-09-30 close, D=92 days. USD returns: "
        + ", ".join(f"{a}={q3_returns_usd[a]:.6f}" for a in sorted(q3_returns_usd))
        + "; local-currency returns: "
        + ", ".join(f"{a}={q3_returns_local[a]:.6f}" for a in sorted(q3_returns_local))
        + ".",
    )

    # --- Required Q3: 2026 fees by account --------------------------------
    fees_by_acct = data.fees_by_account_2026()
    add(
        "Q03",
        "How much did each account pay in fees in 2026, in USD?",
        "fees",
        True,
        {a: money(v) for a, v in sorted(fees_by_acct.items())},
        "USD",
        "FEE transactions in 2026 converted at each fee date's FX rate to USD. "
        "ACC-3 excludes T0127 (31.47 CHF, no CHF FX rate); it is flagged separately. "
        "Local ACC-3 EUR fees = 310.50 EUR; see Q33 for with/without T0127 detail.",
    )
    acc3_fee = data.acc3_fee_detail()
    add(
        "Q33",
        "What were ACC-3's 2026 fees with and without T0127, in local currency and USD?",
        "fees",
        True,
        acc3_fee,
        "mixed: local currency and USD",
        "T0127 is a 31.47 CHF fee in ACC-3 (EUR account) with no CHF exchange rate in "
        "fx_rates.csv. Without T0127: 310.50 EUR converted at each EUR fee date. With T0127: "
        "local currencies are reported separately (EUR + CHF cannot be summed without a CHF "
        "rate); a USD total including T0127 is not computable, so USD is reported excluding it "
        "and T0127 is flagged.",
    )

    # --- Required Q4: realized gain on all 2026 sales ---------------------
    realized_rows = data.realized_gain_rows()
    realized_total_2026 = sum(
        r["gain_usd"] for r in realized_rows if r["date"][:4] == "2026"
    )
    realized_by_acct = data.realized_gain_by_account_2026()
    add(
        "Q04",
        "What is the realized gain on all sales in 2026, in USD?",
        "realized_gain",
        True,
        money(realized_total_2026),
        "USD",
        "Sum over all 2026 SELL transactions of (proceeds - units sold x average cost), "
        "in local currency, converted to USD at each sale date's FX rate. Average cost is "
        "per account and security, recomputed after each BUY; sells do not change average "
        "cost. Fees are not part of cost. Sales: T0084, T0092, T0094, T0103, T0116, T0126, "
        "T0128.",
    )
    add(
        "Q23",
        "What is the realized gain by account on sales in 2026, in USD?",
        "realized_gain",
        True,
        {a: money(v) for a, v in sorted(realized_by_acct.items())},
        "USD",
        "Same average-cost method as Q04, grouped by account. Values converted at each "
        "sale date's FX rate.",
    )

    # --- Required Q5: equity share on 2026-06-30 (including cash) ---------
    eq_share_incl = data.securities_value_usd(
        "2026-06-30", asset_class=EQUITY_CLASS
    ) / data.total_value_usd("2026-06-30")
    eq_share_excl = data.securities_value_usd(
        "2026-06-30", asset_class=EQUITY_CLASS
    ) / data.securities_value_usd("2026-06-30")
    add(
        "Q05",
        "What is the equity share of the total portfolio on 2026-06-30?",
        "allocation",
        True,
        ratio(eq_share_incl),
        "ratio",
        "Equity market value (asset_class='equity') divided by total market value of all "
        "accounts including cash on 2026-06-30. "
        f"Excluding cash, equity share = {eq_share_excl:.6f} (see Q07).",
    )
    add(
        "Q07",
        "What is the equity share of the portfolio on 2026-06-30 excluding cash?",
        "allocation",
        True,
        ratio(eq_share_excl),
        "ratio",
        "Equity market value divided by total securities market value (equities + bonds), "
        "excluding cash, on 2026-06-30.",
    )

    # --- Required Q6: 2025 bond fund dividend yield (unanswerable) --------
    add(
        "Q06",
        "What was the bond fund's dividend yield in 2025?",
        "bond_funds",
        False,
        None,
        None,
        "2025 predates the dataset. The earliest data date is 2026-01-02; no 2025 prices, "
        "transactions or dividends exist, so the yield cannot be computed.",
        reason="No 2025 data: dataset covers 2026-01-02 to 2026-11-30 only.",
    )

    # --- Per-account market values on several dates -----------------------
    for qid, vdate in (
        ("Q08", "2026-03-31"),
        ("Q09", "2026-06-30"),
        ("Q10", "2026-09-30"),
        ("Q11", "2026-11-30"),
    ):
        add(
            qid,
            f"What were the market values of each account in USD on {vdate}?",
            "valuation",
            True,
            {
                a: money(v)
                for a, v in sorted(data.market_value_by_account_usd(vdate).items())
            },
            "USD",
            f"Per-account market value (securities + cash) at close on {vdate}, converted "
            "to USD at that date's FX. GB1 close divided by 100; T0127 excluded.",
        )

    add(
        "Q12",
        "What is the total market value of all accounts in USD on 2026-11-30?",
        "valuation",
        True,
        money(data.total_value_usd("2026-11-30")),
        "USD",
        "Securities plus cash across all accounts at the last data date, 2026-11-30, "
        "converted to USD. T0127 excluded.",
    )
    add(
        "Q37",
        "What is the total market value of all accounts in USD on 2026-06-30?",
        "valuation",
        True,
        money(data.total_value_usd("2026-06-30")),
        "USD",
        "Securities plus cash across all accounts at 2026-06-30 close, converted to USD.",
    )

    # --- Cash balances -----------------------------------------------------
    cash_sep30 = {
        a: c * data.fx_rate(data.accounts[a]["currency"], Q3_END)
        for a, c in data.cash_local_on(Q3_END).items()
    }
    add(
        "Q13",
        "What is each account's cash balance in USD on 2026-09-30?",
        "cash",
        True,
        {a: money(v) for a, v in sorted(cash_sep30.items())},
        "USD",
        "Local cash from all transactions up to 2026-09-30 (inflows DEPOSIT/SELL/DIVIDEND/"
        "INTEREST, outflows BUY/WITHDRAWAL/FEE), converted at 2026-09-30 FX. T0127 excluded.",
    )
    add(
        "Q14",
        "What is the total cash balance across all accounts in USD on 2026-09-30?",
        "cash",
        True,
        money(sum(cash_sep30.values())),
        "USD",
        "Sum of per-account cash balances in USD on 2026-09-30, excluding T0127.",
    )

    # --- Income totals by account -----------------------------------------
    div_by_acct = data.income_by_account_2026("DIVIDEND")
    int_by_acct = data.income_by_account_2026("INTEREST")
    add(
        "Q15",
        "How much dividend income did each account receive in 2026, in USD?",
        "income",
        True,
        {a: money(v) for a, v in sorted(div_by_acct.items())},
        "USD",
        "DIVIDEND transactions in 2026 converted to USD at each payment date's FX rate.",
    )
    add(
        "Q16",
        "What were total dividends received across all accounts in 2026, in USD?",
        "income",
        True,
        money(sum(div_by_acct.values())),
        "USD",
        "Sum of 2026 DIVIDEND transactions across accounts, converted at each payment "
        "date's FX rate.",
    )
    add(
        "Q17",
        "How much interest income did each account receive in 2026, in USD?",
        "income",
        True,
        {a: money(v) for a, v in sorted(int_by_acct.items())},
        "USD",
        "INTEREST transactions in 2026 converted to USD at each payment date's FX rate.",
    )
    add(
        "Q18",
        "What was total interest received across all accounts in 2026, in USD?",
        "income",
        True,
        money(sum(int_by_acct.values())),
        "USD",
        "Sum of 2026 INTEREST transactions across accounts, converted at each payment "
        "date's FX rate.",
    )

    # --- Bond / allocation ------------------------------------------------
    bond_mv_sep30 = data.securities_value_usd(Q3_END, asset_class=BOND_CLASS)
    total_mv_sep30 = data.total_value_usd(Q3_END)
    sec_mv_sep30 = data.securities_value_usd(Q3_END)
    add(
        "Q19",
        "What is the bond share of the total portfolio on 2026-09-30 (including cash)?",
        "allocation",
        True,
        ratio(bond_mv_sep30 / total_mv_sep30),
        "ratio",
        "Bond funds USBF + EUBF market value divided by total market value of all accounts "
        "including cash on 2026-09-30.",
    )
    add(
        "Q20",
        "What is the bond share of the portfolio on 2026-09-30 excluding cash?",
        "allocation",
        True,
        ratio(bond_mv_sep30 / sec_mv_sep30),
        "ratio",
        "Bond funds USBF + EUBF market value divided by total securities market value "
        "(equities + bonds) on 2026-09-30, excluding cash.",
    )
    add(
        "Q21",
        "What were the market values of USBF and EUBF separately on 2026-09-30, in USD?",
        "bond_funds",
        True,
        {
            "USBF": money(data.security_value_usd("USBF", Q3_END)),
            "EUBF": money(data.security_value_usd("EUBF", Q3_END)),
        },
        "USD",
        "USBF and EUBF reported separately (not combined) at 2026-09-30, USD at that "
        "date's FX.",
    )

    # --- Unrealized gain ---------------------------------------------------
    unrealized_sep30 = data.unrealized_gain_usd(Q3_END)
    add(
        "Q22",
        "What is the total unrealized gain on securities held on 2026-09-30, in USD?",
        "unrealized_gain",
        True,
        money(unrealized_sep30),
        "USD",
        "For each account+security position still held on 2026-09-30: units x adjusted "
        "close minus units x average cost, in local currency, converted to USD at "
        "2026-09-30 FX. GB1 close divided by 100. Fees excluded from cost.",
    )

    # --- Single-account Modified Dietz with an external flow -------------
    acc4_q3, acc4_q3_detail = data.modified_dietz(Q3_START, Q3_END, "ACC-4")
    add(
        "Q24",
        "What was ACC-4's Modified Dietz return in Q3 2026, in USD?",
        "returns",
        True,
        ratio(acc4_q3),
        "ratio",
        "Single-account Modified Dietz in USD: start value at 2026-06-30 close, end at "
        "2026-09-30 close, D=92 days. Includes the 32,200 GBP deposit on 2026-08-21 "
        "(d_i=52 days, weight (92-52)/92), converted to USD at the flow-date GBP FX; this "
        "tests the Dietz weighting, unlike a flow-free period.",
    )
    add(
        "Q25",
        "What were the Q3 2026 Modified Dietz returns by account in USD?",
        "returns",
        True,
        {a: ratio(v) for a, v in sorted(q3_returns_usd.items())},
        "ratio",
        "Per-account Modified Dietz in USD for Q3 2026 (2026-06-30 close to 2026-09-30 "
        "close, D=92 days); external flows DEPOSIT/WITHDRAWAL converted at flow-date FX. "
        "Dividends, interest and fees are performance, not flows.",
    )
    add(
        "Q26",
        "What were the Q3 2026 Modified Dietz returns by account in local currency?",
        "returns",
        True,
        {a: ratio(v) for a, v in sorted(q3_returns_local.items())},
        "ratio",
        "Side note to Q25: same Modified Dietz calculation in each account's local "
        "currency (EUR for ACC-3, GBP for ACC-4, USD for ACC-1/ACC-2), showing the effect "
        "of FX movements.",
    )

    # --- Deposits / withdrawals -------------------------------------------
    deposits, withdrawals, net_flows = data.external_flow_totals_2026()
    add(
        "Q27",
        "What were total deposits across all accounts in 2026, in USD?",
        "flows",
        True,
        money(deposits),
        "USD",
        "DEPOSIT transactions in 2026, each converted to USD at its own date's FX rate.",
    )
    add(
        "Q28",
        "What were total withdrawals across all accounts in 2026, in USD (positive amount)?",
        "flows",
        True,
        money(withdrawals),
        "USD",
        "WITHDRAWAL transactions in 2026 (reported as positive magnitude), converted to "
        "USD at its own date's FX rate. There is one withdrawal: T0102 on 2026-09-02.",
    )
    add(
        "Q29",
        "What were net external flows across all accounts in 2026, in USD?",
        "flows",
        True,
        money(net_flows),
        "USD",
        "Total deposits minus total withdrawals, each converted at its own date's FX rate. "
        "External flows are DEPOSIT and WITHDRAWAL only.",
    )

    # --- 2026 bond fund yields --------------------------------------------
    usbf_yield, usbf_detail = data.dividend_yield_2026("USBF")
    eubf_yield, eubf_detail = data.dividend_yield_2026("EUBF")
    add(
        "Q30",
        "What was USBF's dividend yield for 2026 (year to date, Jan-Nov 2026, not annualized)?",
        "bond_funds",
        True,
        ratio(usbf_yield),
        "ratio",
        "2026 year-to-date, not annualized: USBF dividends received (converted to USD at "
        "payment-date FX) divided by the average of month-end USBF holding market values "
        "(USD at month-end FX) across the 11 month-ends from 2026-01-30 through 2026-11-30. "
        "Pre-purchase month-ends (e.g. Jan 2026) contribute zero market value. "
        "Local-currency yield equals USD yield (USD fund).",
    )
    add(
        "Q31",
        "What was EUBF's dividend yield for 2026 (year to date, Jan-Nov 2026, not annualized)?",
        "bond_funds",
        True,
        ratio(eubf_yield),
        "ratio",
        "2026 year-to-date, not annualized: EUBF dividends received (converted to USD at "
        "payment-date FX) divided by the average of month-end EUBF holding market values "
        "(USD at month-end FX) across the 11 month-ends from 2026-01-30 through 2026-11-30. "
        "Pre-purchase month-ends contribute zero market value. "
        f"Local-currency (EUR) yield, as a note, is {eubf_detail['yield_local']:.6f}.",
    )

    # --- GB1 pence quirk ---------------------------------------------------
    gb1_mv_corrected = data.security_value_usd(GB1_ID, Q3_END)
    gb1_mv_uncorrected = sum(
        u
        for (_a, s), (u, _avg) in data.holdings_on(Q3_END).items()
        if s == GB1_ID
    ) * data.raw_close(GB1_ID, Q3_END) * data.fx_rate(
        data.securities[GB1_ID]["currency"], Q3_END
    )
    add(
        "Q32",
        "What is the market value of GB1 in USD on 2026-09-30?",
        "valuation",
        True,
        money(gb1_mv_corrected),
        "USD",
        "GB1 is quoted in pence: close is divided by 100 before multiplying by units and "
        f"GBP-to-USD FX. Corrected value = {money(gb1_mv_corrected):.2f} USD; without "
        f"the pence correction it would be {money(gb1_mv_uncorrected):.2f} USD (100x).",
    )

    # --- Unanswerable questions -------------------------------------------
    add(
        "Q34",
        "What is the total market value of all accounts in USD on 2026-12-31?",
        "valuation",
        False,
        None,
        None,
        "The dataset ends on 2026-11-30, so prices and FX rates for 2026-12-31 do not exist.",
        reason="Requested date 2026-12-31 is after the last data date 2026-11-30.",
    )
    add(
        "Q35",
        "What were total dividends received in 2025?",
        "income",
        False,
        None,
        None,
        "Transactions only start on 2026-01-07; there are no 2025 transactions in the data.",
        reason="No 2025 data: dataset covers 2026-01-02 to 2026-11-30 only.",
    )
    add(
        "Q36",
        "What is the USD value of the T0127 CHF fee?",
        "fees",
        False,
        None,
        None,
        "T0127 is 31.47 CHF in ACC-3 (EUR account). fx_rates.csv contains only USD, EUR "
        "and GBP; no CHF exchange rate exists, so T0127 cannot be converted to USD. It is "
        "excluded from all USD totals and flagged.",
        reason="No CHF exchange rate in fx_rates.csv, so the CHF fee cannot be converted to USD.",
    )

    qs.sort(key=lambda q: int(q["id"][1:]))
    return qs


def verify_required(con, data):
    print("\nSTEP 4 - REQUIRED ANSWER VERIFICATION (SQL vs Python loop)")
    print("-" * 100)
    print(f"{'Question':<20} {'SQL result':<38} {'Python result':<38} {'Match'}")
    print("-" * 100)

    sql_results = {}
    py_results = {}

    # Q1
    sql_results["Q01"] = sql_total_market_value(con, Q3_END)
    py_results["Q01"] = data.total_value_usd(Q3_END)

    # Q2
    best_sql, sql_returns = sql_q3_returns(con)
    sql_results["Q02"] = best_sql
    py_returns = {
        a: data.modified_dietz(Q3_START, Q3_END, a)[0] for a in sorted(data.accounts)
    }
    py_results["Q02"] = max(py_returns, key=py_returns.get)

    # Q3
    sql_results["Q03"] = sql_fees_by_account_2026(con)
    py_results["Q03"] = data.fees_by_account_2026()

    # Q4
    sql_results["Q04"] = sql_realized_gain_all_sales_2026(con)
    py_results["Q04"] = sum(
        r["gain_usd"]
        for r in data.realized_gain_rows()
        if r["date"][:4] == "2026"
    )

    # Q5
    sql_results["Q05"] = sql_equity_share_including_cash(con, "2026-06-30")
    py_results["Q05"] = data.securities_value_usd(
        "2026-06-30", asset_class=EQUITY_CLASS
    ) / data.total_value_usd("2026-06-30")

    # Q6 (unanswerable): confirm no 2025 data in SQL and Python
    sql_2025 = con.sql(
        "SELECT (SELECT count(*) FROM prices WHERE date < DATE '2026-01-01') + "
        "(SELECT count(*) FROM transactions WHERE date < DATE '2026-01-01')"
    ).fetchone()[0]
    py_2025 = sum(1 for d in data.price_dates if d < DATA_START) + sum(
        1 for t in data.txns if t["date"] < DATA_START
    )
    sql_results["Q06"] = f"unanswerable (2025 rows={sql_2025})"
    py_results["Q06"] = f"unanswerable (2025 rows={py_2025})"

    labels = {
        "Q01": "Q1 total MV 9/30",
        "Q02": "Q2 highest Q3 ret",
        "Q03": "Q3 fees by acct",
        "Q04": "Q4 realized gain",
        "Q05": "Q5 equity share",
        "Q06": "Q6 2025 bond yld",
    }

    def fmt(v):
        if isinstance(v, dict):
            return "{" + ", ".join(f"{k}:{fmt(x)}" for k, x in sorted(v.items())) + "}"
        if isinstance(v, float):
            return f"{v:.4f}"
        return str(v)

    def compare(a, b, tol=0.01):
        if isinstance(a, dict) and isinstance(b, dict):
            if set(a) != set(b):
                return False
            return all(abs(a[k] - b[k]) <= tol for k in a)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(a - b) <= tol
        return a == b

    all_ok = True
    for qid in ("Q01", "Q02", "Q03", "Q04", "Q05", "Q06"):
        ok = compare(sql_results[qid], py_results[qid])
        all_ok = all_ok and ok
        print(
            f"{labels[qid]:<20} {fmt(sql_results[qid]):<38} {fmt(py_results[qid]):<38} "
            f"{'OK' if ok else 'MISMATCH'}"
        )
    assert all_ok, "Required answer verification failed"

    # GB1 with and without pence correction
    gb1_units = sum(
        u
        for (_a, s), (u, _avg) in data.holdings_on(Q3_END).items()
        if s == GB1_ID
    )
    raw_close = data.raw_close(GB1_ID, Q3_END)
    gbp_fx = data.fx_rate("GBP", Q3_END)
    corrected = gb1_units * (raw_close / GB1_PRICE_DIVISOR) * gbp_fx
    uncorrected = gb1_units * raw_close * gbp_fx
    print("\nGB1 market value on 2026-09-30 (ACC-4):")
    print(f"  units held = {gb1_units:.0f}, raw close = {raw_close:.2f} pence, GBP/USD = {gbp_fx:.4f}")
    print(f"  WITH pence correction (close / 100): {corrected:,.2f} USD")
    print(f"  WITHOUT pence correction (naive):    {uncorrected:,.2f} USD")
    assert abs(corrected - data.security_value_usd(GB1_ID, Q3_END)) < 0.01
    return {
        "Q01": (sql_results["Q01"], py_results["Q01"]),
        "Q02": (sql_results["Q02"], py_results["Q02"]),
        "Q03": (sql_results["Q03"], py_results["Q03"]),
        "Q04": (sql_results["Q04"], py_results["Q04"]),
        "Q05": (sql_results["Q05"], py_results["Q05"]),
        "Q06": (sql_results["Q06"], py_results["Q06"]),
    }


def main():
    data = PortfolioData(DATA_DIR)
    verify_data_facts(data)
    questions = build_questions(data)
    con = sql_conn(DATA_DIR)
    verify_required(con, data)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(questions, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"\nWrote {len(questions)} questions to {OUT_PATH}")


if __name__ == "__main__":
    main()
