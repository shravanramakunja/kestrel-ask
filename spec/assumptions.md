# Data assumptions and quirks (Kestrel "Ask My Portfolio")

Data coverage: 2026-01-02 to 2026-11-30, business days only (237 price/FX dates, identical sets; weekdays only). Transactions: 142 rows across 42 dates, 2026-01-07 to 2026-11-30. Accounts: 4; securities: 10. Base currency: USD.

1. **Data starts in 2026; no 2025 data.** The required 2025 bond fund dividend yield question is unanswerable: there are no 2025 prices, FX rates, transactions or dividends. (The earliest price/FX date is 2026-01-02; earliest transaction is 2026-01-07.)
2. **T0127 is a 31.47 CHF fee in ACC-3 (EUR account).** `fx_rates.csv` has USD, EUR and GBP only, no CHF rate. Exclude T0127 from all USD totals and from ACC-3 local cash/local-return calculations, and report it as a flagged item. Consequence: ACC-3's cash balance is overstated by that 31.47 CHF fee after 2026-10-19 (does not affect required answers dated on or before 2026-09-30, but affects later balances). For fees by account, ACC-3 is reported without T0127: 310.50 EUR / 334.71 USD; with T0127: 310.50 EUR + 31.47 CHF, and a USD total including CHF is not computable.
3. **Dividend yield denominator (chosen definition).** Dividends received in the period (converted to USD at payment-date FX) divided by the average market value of that holding (converted to USD at each month-end FX) over the month-ends from the first to the last month-end in the period. The 2026 figure is **year-to-date, not annualized**: Jan-Nov 2026, 11 month-ends (Jan 30 through Nov 30), and includes month-ends before a fund was purchased with zero holding value. USBF 0.032430 (3.243%), EUBF 0.031896 (3.190%; local EUR 0.031898). The 2025 version is unanswerable.
4. **"Bond fund" means USBF and EUBF.** Report each separately, not combined.
5. **Each account holds cash in its own currency and every transaction moves cash.** Market value = securities (`units x close x FX`) + cash (`local cash x FX`), including all transactions up to and including the valuation date. T0127 excluded as in item 2.
6. **Interest and dividends are performance; external flows are DEPOSIT and WITHDRAWAL only.** Withdrawals are negative flows. Fees count as performance, not flows. Modified Dietz uses start value = close of the day before the period, end value = close of the last day, flows in `(start_date, end_date]` converted at each flow's own date FX, `D = days from start date to end date`, `w_i = (D - d_i) / D`. Local-currency return is reported as a side note for EUR/GBP accounts. Realized gain uses average cost per account+security recomputed after each BUY (sells do not change average; fees excluded from cost), converted at sale-date FX. Unrealized gain = held units' market value minus their average cost, at valuation-date FX.
7. **GB1 (Marlow Engineering plc) is priced in pence, not GBP.** Use GBP price = `close / 100` everywhere a GB1 price is used (market value, unrealized gain, etc.). This is the only security with this issue: BUY/SELL amounts equal `units x close / 100` for GB1 (e.g., T0046: 98,124.38 GBP / 7,247 units = 13.54 GBP while close = 1,354 pence), and equal `units x close` for every other security (all other implied-price/close ratios are 1.0). On 2026-09-30, GB1 corrected market value is 106,796.42 USD versus 10,679,641.56 USD without the pence correction.

Verified clean: all 142 transaction amounts positive; cash directions consistent and no account's running cash balance goes negative; only T0127 has a transaction/account currency mismatch; no duplicate price/FX dates.

## Phase 2 findings

### Part A
- No mismatches: fresh views written from these assumptions match `evals/expected_answers.json` for all six required questions plus the GB1 value on 2026-09-30.
- `dividend_yield` returns zero rows for the 2025 range (no 2025 price dates), which matches the unanswerable Q06 expectation. Sanity check for 2026: USBF 0.032430 and EUBF 0.031896, matching Q30/Q31.
- `modified_dietz` uses the latest `daily_values` row on or before the requested date, so non-business dates resolve to the latest earlier row; Q3 2026 returns match the key.
- DuckDB 1.5.6 handles the table macros (`modified_dietz`, `dividend_yield`) with `WITH` CTEs; `read_csv_auto` infers dates as DATE and blank CSV fields as NULL.
- T0127 is excluded from `ledger` and exposed in `excluded_items`; the SQL comment notes ACC-3 cash is overstated after 2026-10-19.

### Part B
- All 16 tests pass (7 view tests + 9 validator tests). No view/definition mismatch found.
- Prompt v1 is deliberately simple and was not tuned. Observed v1 failures:
  - Q02 generated wrong SQL (start date 2026-07-01 instead of 2026-06-30; flow filter `type NOT IN ('deposit','withdrawal')` in lowercase, wrong semantics) but still returned ACC-3 by luck.
  - Q03 used lowercase `'fee'` against uppercase stored type values, returning zero rows and "no data found".
  - Q06 did not refuse with `can_answer: false`; it queried 2025 and returned "no data found" (and used asset_class `'Bond Fund'` instead of `'bond'`).
- Q01, Q04, and Q05 matched expected values through the CLI.
- v1 model answers may include Unicode narrow no-break spaces/non-breaking hyphens; CLI JSON escapes them safely.


