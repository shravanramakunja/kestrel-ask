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


## Phase 3 scoring decisions (recorded before the first eval run)

Date decided: <today's date>. Written before any v1 eval results were seen.

### Q6 and unanswerable questions: strict refusal
- An unanswerable question passes only if the agent returns can_answer=false
  with a reason.
- Observed in Phase 2 (prompt v1): Q6 (bond fund yield 2025) was not refused.
  The agent queried 2025 dates, got no rows and answered "no data found" with
  can_answer=true.
- Scoring: "no data found" = FAIL, flagged `partial` (no wrong number was
  given, but the refusal rule did not fire). A returned number = FAIL, flagged
  `confident_wrong`.
- Reason: "the data cannot answer this" and "my query returned nothing" are
  different statements. The second can also mean a bad filter.

### Q2 "lucky pass": right answer, wrong SQL
- Observed in Phase 2 (prompt v1): Q2 returned ACC-3, which is correct, but the
  generated SQL was wrong, so the match was luck.
- Scoring: accuracy is based on the final answer, so a lucky pass counts as a
  pass. It is flagged `right_answer_wrong_path` and reported separately next to
  accuracy.
- Consequence: v1 accuracy is slightly inflated. Stated in the README.
- Reason: judging SQL quality automatically is unreliable; the view-usage flag
  is a cheap, objective proxy (modified_dietz, realized_gains, dividend_yield).

### Known limits
- 37 questions: one question is 2.7 points, so differences of 1-2 questions
  are noise.
- Temperature 0 is not bit-for-bit deterministic; each run is one sample.
- v2 is written after reading v1's failures on the same questions, so its
  gain is partly in-sample.

## Phase 3 findings

### Part A
- Scoring rules used (constants at top of `evals/run_evals.py`): amount tolerance `0.01`, fraction/ratio tolerance `0.0001`; compare raw returned rows, not the sentence; by-account dicts require every expected `(key, value)` pair in a row; text answer must appear in the first row; unanswerable passes only with `can_answer: false` and a reason; `no data found` with `can_answer: true` fails flagged `partial`; a numeric result fails flagged `confident_wrong`; exceptions fail with `error` and the run continues.
- Q33 nested expected dict: every numeric leaf must appear in raw returned rows; non-numeric note strings are ignored. This is an extra convention beyond the explicit by-account rule.
- `sentence_faithful` compares number tokens (thousands separators removed) from the answer to the formatted rows; `views_used` scans SQL for known tables/views; path flags require `modified_dietz` for returns, `realized_gains` for realized_gain, and `dividend_yield` for yield questions. Blank prices in `configs.yaml` report cost as n/a.
- v1 baseline: 24/37 (64.9%). Partial=2 (Q06, Q36); confident_wrong=0; right_answer_wrong_path=1 (Q02 lucky pass); sentence_faithful=13.5%.
- Harness/run observations: Q16 hit a Groq 429 rate-limit error after retries and was recorded with `error`, run continued; retries occurred on Q06, Q24, Q26. `delay_s` was 2s against a 10 RPM limit; may need a larger delay for reruns. No view/data contract mismatches were found; all 25 tests passed.
### Phase 3 Part B
- Wrote `agent/prompts/v2.txt` from v1 plus rules traced to observed v1 failures only (Q06 date refusal, Q17/Q27/Q28 uppercase types, Q29 external flows, Q33/Q36 T0127/ledger, Q22/Q32 prices_fixed, Q02/Q24/Q25/Q26 modified_dietz, Q22 unrealized gain cost basis). No eval examples copied.
- Tried `python evals/run_evals.py --run all`, but Groq free-tier RPD limit (100/day) was reached: v1 had 34 rate-limit errors, v2 had 37. No valid v1-vs-v2 comparison; results files were overwritten by this rate-limited attempt. Rerun needed after quota reset or higher tier.
- Earlier clean Part A v1 baseline remains 24/37 (64.9%); no further prompt tuning done.
### Phase 3 Part B results (after separate keys)
- v1 rerun (key 1): 23/37 (62.2%); v2 (key 2): 31/37 (83.8%); model `openai/gpt-oss-20b`.
- Fixed v1 -> v2: Q03, Q16, Q17, Q24, Q25, Q26, Q27, Q28, Q29, Q32.
- Worse v1 -> v2: Q02, Q21.
- v2 remaining failures: Q02 (wrong path/wrong flow SQL, picked ACC-1), Q06 (partial), Q21 (filtered name instead of security_id, no rows), Q22 (rate-limit error), Q33 (rate-limit error), Q36 (partial).
- v1 failures included Q03 lowercase `fee` and Q06 RateLimitError; no further prompt tuning performed.
### Phase 3 Part B follow-up
- Two v2 partials returned `no data found` instead of refusing: Q06 (2025 date; date rule exists but was not followed) and Q36 (CHF conversion; not covered by v2 - known gap; any fix would be an unmeasured v3).
- Q02 regression: v2 fixed the start date but skipped `modified_dietz` and kept inverted flow filtering, picking ACC-1. Q21 regression: v2 filtered `securities.name` instead of `security_id`, returning no rows.
- Prompt hygiene: every added v2 line maps to a failure ID in the change log; there are no worked examples; GB1 note is supported by Q22/Q32. v2 passes with `right_answer_wrong_path` = 0.

## Phase 4 findings

### Part A (API)
- `agent.ask()` returns keys `answer, sql, rows, can_answer, reason, tokens_in, tokens_out, latency_s, retries`; no `columns` key. `rows` is a list of dicts, so column names are the dict keys and no change to `agent/agent.py` was needed.
- No-data-found is `answer == "no data found"`, `can_answer == True`, `rows == []`, with SQL present. Refusal is `can_answer == False` with `reason` set and `sql == None`.
- API status rules: `refused` when `can_answer is False`; `no_data` when answer is "no data found" or rows are empty; `error` when `ask()` raises; otherwise `answered`. Errors return HTTP 200 with a generic message; details are logged server-side only.
- API makes values JSON-safe: Decimal/date/datetime -> text; NaN/inf -> null. Startup builds `portfolio.duckdb` if missing and `/health` reports `ok: false` + generic `db_error` if that build fails.
- `spec/DESIGN.md` is missing, so Part B (React page) is blocked until it is added. No design deviations yet.

### Phase 4 Part B (React page)
- `spec/DESIGN (1).md` was present; copied verbatim to `spec/DESIGN.md`. `web/src/tokens.css` matches the DESIGN.md `:root` block exactly.
- Built Vite + React + plain CSS page with DM Sans bundled via @fontsource/dm-sans; no Tailwind/UI kit/icons/images/state library; Vite proxies `/ask` and `/health`.
- `npm install` needed `--include=dev` because the environment had omit=dev / NODE_ENV=production. `npm run build` succeeded (163ms). Browser/visual checks were not run.
- Design deviations: primary button border uses `var(--color-slate)` because #2c2e34 has no token and App.css forbids raw hex; SQL block uses system monospace (allowed exception); Refused badge uses Obsidian text on Ember for contrast.

### Phase 3 Part B retry/pricing reconciliation
- Q22/Q33 rerun after Groq 429s: Q22 passed, Q33 still failed (T0127/CHF handling), so reconciled v2 is 32/37 (86.5%) vs raw 31/37 (83.8%).
- Groq official model page prices: $0.17 per 1M input and $0.36 per 1M output tokens. Cost recomputed from stored token counts: avg $0.000437/question (v1), $0.000529/question (v2).
- README analysis filled; `evals/results.md` updated.
