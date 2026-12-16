from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
VIEWS_SQL = Path(__file__).resolve().parent / "views.sql"
DB_PATH = ROOT / "portfolio.duckdb"


def load_csvs(con):
    for table in ("accounts", "securities", "transactions", "prices", "fx_rates"):
        csv_path = str(DATA_DIR / f"{table}.csv")
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_csv_auto(?)", [csv_path])


def build_realized_gains(con):
    """Build average-cost realized gains in Python and register as a table."""
    con.execute("DROP TABLE IF EXISTS realized_gains")
    con.execute(
        """
        CREATE TABLE realized_gains (
            txn_id VARCHAR,
            date DATE,
            account_id VARCHAR,
            security_id VARCHAR,
            units_sold DOUBLE,
            proceeds_local DOUBLE,
            avg_cost_local DOUBLE,
            gain_local DOUBLE,
            currency VARCHAR,
            fx_to_usd DOUBLE,
            gain_usd DOUBLE
        )
        """
    )

    rows = con.execute(
        """
        SELECT txn_id, date, account_id, type, security_id, units, amount, currency
        FROM transactions
        ORDER BY date, txn_id
        """
    ).fetchall()

    holdings = {}
    out = []
    for txn_id, date, account_id, txn_type, security_id, units, amount, currency in rows:
        if txn_type == "BUY":
            old_units, old_avg = holdings.get((account_id, security_id), (0.0, 0.0))
            new_units = old_units + units
            new_avg = (old_units * old_avg + amount) / new_units
            holdings[(account_id, security_id)] = (new_units, new_avg)
        elif txn_type == "SELL":
            old_units, old_avg = holdings[(account_id, security_id)]
            gain_local = amount - units * old_avg
            fx = con.execute(
                """
                SELECT rate_to_usd
                FROM fx_rates
                WHERE currency = ?
                  AND date <= ?
                ORDER BY date DESC
                LIMIT 1
                """,
                [currency, date],
            ).fetchone()[0]
            out.append(
                (
                    txn_id,
                    date,
                    account_id,
                    security_id,
                    units,
                    amount,
                    old_avg,
                    gain_local,
                    currency,
                    fx,
                    gain_local * fx,
                )
            )
            holdings[(account_id, security_id)] = (old_units - units, old_avg)

    con.executemany("INSERT INTO realized_gains VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", out)


def build_db(db_path: Path = DB_PATH):
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    load_csvs(con)
    con.execute(VIEWS_SQL.read_text(encoding="utf-8"))
    build_realized_gains(con)
    con.close()
    return db_path


if __name__ == "__main__":
    path = build_db()
    print(f"Built {path}")
