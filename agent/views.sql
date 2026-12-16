-- Fresh SQL views/macros for Phase 2, written from spec/assumptions.md.
-- Definitions: market value = securities (units x price x FX) + cash; GB1 price
-- is quoted in pence so every price goes through prices_fixed; T0127 is excluded
-- from ledger (no CHF rate). ACC-3 cash is overstated by the T0127 fee after 2026-10-19.

CREATE OR REPLACE VIEW prices_fixed AS
SELECT security_id,
       date,
       CASE WHEN security_id = 'GB1' THEN close / 100.0 ELSE close END AS close_local
FROM prices;

CREATE OR REPLACE VIEW ledger AS
SELECT a.txn_id,
       a.date,
       a.account_id,
       a.type,
       a.security_id,
       a.units,
       a.amount,
       a.currency,
       a.cash_effect_local,
       a.fx_to_usd,
       a.cash_effect_local * a.fx_to_usd AS cash_effect_usd
FROM (
    SELECT t.txn_id,
           t.date,
           t.account_id,
           t.type,
           t.security_id,
           t.units,
           t.amount,
           t.currency,
           CASE
               WHEN t.type IN ('DEPOSIT', 'SELL', 'DIVIDEND', 'INTEREST') THEN t.amount
               WHEN t.type IN ('BUY', 'WITHDRAWAL', 'FEE') THEN -t.amount
           END AS cash_effect_local,
           (
               SELECT f.rate_to_usd
               FROM fx_rates f
               WHERE f.currency = t.currency
                 AND f.date <= t.date
               ORDER BY f.date DESC
               LIMIT 1
           ) AS fx_to_usd
    FROM transactions t
    -- T0127 (31.47 CHF fee in ACC-3) is excluded: no CHF rate exists. ACC-3 cash
    -- is overstated by this fee after 2026-10-19.
    WHERE t.txn_id <> 'T0127'
) a;

CREATE OR REPLACE VIEW excluded_items AS
SELECT txn_id,
       date,
       account_id,
       type,
       security_id,
       units,
       amount,
       currency,
       'CHF fee with no CHF exchange rate in fx_rates.csv; excluded from ledger and all USD/local totals. ACC-3 cash is overstated by this fee after 2026-10-19.' AS reason
FROM transactions
WHERE txn_id = 'T0127';

CREATE OR REPLACE VIEW daily_values AS
WITH price_dates AS (
    SELECT DISTINCT date FROM prices
),
positions AS (
    SELECT a.account_id,
           d.date,
           s.security_id,
           s.asset_class,
           COALESCE(SUM(
               CASE
                   WHEN l.type = 'BUY' THEN l.units
                   WHEN l.type = 'SELL' THEN -l.units
                   ELSE 0
               END
           ), 0) AS units
    FROM accounts a
    CROSS JOIN price_dates d
    CROSS JOIN securities s
    LEFT JOIN ledger l
        ON l.account_id = a.account_id
       AND l.security_id = s.security_id
       AND l.type IN ('BUY', 'SELL')
       AND l.date <= d.date
    GROUP BY a.account_id, d.date, s.security_id, s.asset_class
),
cash_daily AS (
    SELECT a.account_id,
           d.date,
           COALESCE(SUM(l.cash_effect_local), 0) AS cash_local
    FROM accounts a
    CROSS JOIN price_dates d
    LEFT JOIN ledger l
        ON l.account_id = a.account_id
       AND l.date <= d.date
    GROUP BY a.account_id, d.date
),
positions_value AS (
    SELECT p.account_id,
           p.date,
           SUM(CASE WHEN p.asset_class = 'equity' THEN p.units * pf.close_local ELSE 0 END) AS equity_local,
           SUM(CASE WHEN p.asset_class = 'bond' THEN p.units * pf.close_local ELSE 0 END) AS bond_local
    FROM positions p
    JOIN prices_fixed pf
        ON pf.security_id = p.security_id
       AND pf.date = p.date
    WHERE p.units <> 0
    GROUP BY p.account_id, p.date
),
local_daily AS (
    SELECT a.account_id,
           d.date,
           a.currency,
           c.cash_local,
           COALESCE(p.equity_local, 0) AS equity_local,
           COALESCE(p.bond_local, 0) AS bond_local,
           c.cash_local + COALESCE(p.equity_local, 0) + COALESCE(p.bond_local, 0) AS total_local
    FROM accounts a
    CROSS JOIN price_dates d
    JOIN cash_daily c
        ON c.account_id = a.account_id
       AND c.date = d.date
    LEFT JOIN positions_value p
        ON p.account_id = a.account_id
       AND p.date = d.date
)
SELECT ld.account_id,
       ld.date,
       ld.currency,
       ld.cash_local,
       ld.equity_local,
       ld.bond_local,
       ld.total_local,
       fx.rate_to_usd AS fx_to_usd,
       ld.cash_local * fx.rate_to_usd AS cash_usd,
       ld.equity_local * fx.rate_to_usd AS equity_usd,
       ld.bond_local * fx.rate_to_usd AS bond_usd,
       ld.total_local * fx.rate_to_usd AS total_usd
FROM local_daily ld
JOIN (
    SELECT a.account_id,
           d.date,
           (
               SELECT f.rate_to_usd
               FROM fx_rates f
               WHERE f.currency = a.currency
                 AND f.date <= d.date
               ORDER BY f.date DESC
               LIMIT 1
           ) AS rate_to_usd
    FROM accounts a
    CROSS JOIN price_dates d
) fx
    ON fx.account_id = ld.account_id
   AND fx.date = ld.date
ORDER BY ld.account_id, ld.date;

CREATE OR REPLACE MACRO modified_dietz(start_date, end_date) AS TABLE
WITH v_start AS (
    SELECT dv.account_id,
           dv.currency,
           dv.total_local,
           dv.total_usd
    FROM daily_values dv
    JOIN (
        SELECT account_id, MAX(date) AS date
        FROM daily_values
        WHERE date <= start_date
        GROUP BY account_id
    ) d
        ON d.account_id = dv.account_id
       AND d.date = dv.date
),
v_end AS (
    SELECT dv.account_id,
           dv.total_local,
           dv.total_usd
    FROM daily_values dv
    JOIN (
        SELECT account_id, MAX(date) AS date
        FROM daily_values
        WHERE date <= end_date
        GROUP BY account_id
    ) d
        ON d.account_id = dv.account_id
       AND d.date = dv.date
),
flows AS (
    SELECT account_id,
           SUM(cash_effect_usd) AS net_flow_usd,
           SUM(cash_effect_local) AS net_flow_local,
           SUM(
               cash_effect_usd
               * (date_diff('day', start_date, end_date)
                  - date_diff('day', start_date, date))
               / date_diff('day', start_date, end_date)
           ) AS weighted_flow_usd,
           SUM(
               cash_effect_local
               * (date_diff('day', start_date, end_date)
                  - date_diff('day', start_date, date))
               / date_diff('day', start_date, end_date)
           ) AS weighted_flow_local
    FROM ledger
    WHERE type IN ('DEPOSIT', 'WITHDRAWAL')
      AND date > start_date
      AND date <= end_date
    GROUP BY account_id
)
SELECT v0.account_id,
       v0.currency,
       v0.total_usd AS v_start_usd,
       v1.total_usd AS v_end_usd,
       COALESCE(f.net_flow_usd, 0) AS net_flow_usd,
       COALESCE(f.weighted_flow_usd, 0) AS weighted_flow_usd,
       (v1.total_usd - v0.total_usd - COALESCE(f.net_flow_usd, 0))
           / (v0.total_usd + COALESCE(f.weighted_flow_usd, 0)) AS return_usd,
       (v1.total_local - v0.total_local - COALESCE(f.net_flow_local, 0))
           / (v0.total_local + COALESCE(f.weighted_flow_local, 0)) AS return_local
FROM v_start v0
JOIN v_end v1
    ON v1.account_id = v0.account_id
LEFT JOIN flows f
    ON f.account_id = v0.account_id
ORDER BY v0.account_id;

CREATE OR REPLACE MACRO dividend_yield(start_date, end_date) AS TABLE
WITH price_dates AS (
    SELECT DISTINCT date
    FROM prices
    WHERE date BETWEEN start_date AND end_date
),
month_ends AS (
    SELECT MAX(date) AS date
    FROM price_dates
    GROUP BY date_trunc('month', date)
),
month_end_units AS (
    SELECT m.date,
           s.security_id,
           s.currency,
           COALESCE(SUM(
               CASE
                   WHEN l.type = 'BUY' THEN l.units
                   WHEN l.type = 'SELL' THEN -l.units
                   ELSE 0
               END
           ), 0) AS units
    FROM month_ends m
    CROSS JOIN securities s
    LEFT JOIN ledger l
        ON l.security_id = s.security_id
       AND l.type IN ('BUY', 'SELL')
       AND l.date <= m.date
    GROUP BY m.date, s.security_id, s.currency
),
month_end_values AS (
    SELECT u.date,
           u.security_id,
           u.units * pf.close_local * (
               SELECT f.rate_to_usd
               FROM fx_rates f
               WHERE f.currency = u.currency
                 AND f.date <= u.date
               ORDER BY f.date DESC
               LIMIT 1
           ) AS value_usd
    FROM month_end_units u
    JOIN prices_fixed pf
        ON pf.security_id = u.security_id
       AND pf.date = u.date
),
average_values AS (
    SELECT security_id,
           AVG(value_usd) AS average_month_end_value_usd
    FROM month_end_values
    GROUP BY security_id
),
dividends AS (
    SELECT security_id,
           SUM(cash_effect_usd) AS dividends_usd
    FROM ledger
    WHERE type = 'DIVIDEND'
      AND date BETWEEN start_date AND end_date
    GROUP BY security_id
),
securities_in_period AS (
    SELECT DISTINCT s.security_id
    FROM month_ends m
    CROSS JOIN securities s
)
SELECT sec.security_id,
       COALESCE(d.dividends_usd, 0) AS dividends_usd,
       av.average_month_end_value_usd,
       CASE
           WHEN av.average_month_end_value_usd > 0
           THEN COALESCE(d.dividends_usd, 0) / av.average_month_end_value_usd
           ELSE NULL
       END AS yield_fraction
FROM securities_in_period sec
JOIN average_values av
    ON av.security_id = sec.security_id
LEFT JOIN dividends d
    ON d.security_id = sec.security_id
ORDER BY sec.security_id;
