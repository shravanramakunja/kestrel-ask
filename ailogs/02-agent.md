# 02 - Agent (Phase 2)

## Prompt I sent (Phase 2 instructions)

Read these first: spec/assumptions.md, spec/02-phase2-agent.pdf,
evals/expected_answers.json, ailogs/01-answer-key.md (for context only).

CONTEXT
Phase 2 of a take-home: an agent that turns a plain-English question into
SQL, runs it in DuckDB, and answers in one sentence. The LLM never does
arithmetic; DuckDB does. Phase 2 ends with prompt v1, a deliberately
simple baseline. Do not tune it. Phase 3 measures v1 and writes v2.

GLOBAL RULES
- Never run 'taste push'. Never create, read or commit a real .env.
- Do not modify data/ or evals/. Do not open, read or copy
  evals/answer_key.py: write the views fresh from spec/assumptions.md so
  the key stays an independent check.
- Do not run git commit. I commit myself.
- Windows shell: no 'make'. Give all run commands as plain python.
- Do not hard-code any model name.
- Keep every file small and readable; I must edit it by hand live.

DEFINITIONS (all also in spec/assumptions.md; if they differ, tell me and
follow assumptions.md)
- GB1 is quoted in pence: prices_fixed divides GB1 close by 100. Every
  price goes through prices_fixed.
- ledger: cash_effect_local positive for DEPOSIT, SELL, DIVIDEND,
  INTEREST; negative for BUY, WITHDRAWAL, FEE. fx_to_usd on the
  transaction date, or the latest earlier date. Exclude T0127 (31.47 CHF
  fee, no CHF rate) and list it in excluded_items with a reason column.
  Comment in the SQL that ACC-3 cash is overstated by this fee after
  2026-10-19.
- daily_values: per account and price date: cash, equity, bond, total, in
  local currency and USD. Market value = units x price x FX + cash.
  Non-business dates use the latest earlier row.
- realized_gains: built in Python in db.py, average cost recomputed after
  each BUY, sells do not change average cost, fees not part of cost; gain
  in local currency and in USD at the sale date's FX. Registered as a
  table.
- modified_dietz(start, end): table macro, per account: v_start_usd,
  v_end_usd, net_flow_usd, weighted_flow_usd, return_usd, return_local as
  fractions. Flows are DEPOSIT and WITHDRAWAL only, start < date <= end,
  weight = (D - d)/D, v_start = close of the start date.
- dividend_yield(start, end): table macro, per security: dividends_usd,
  average month-end value, yield as a fraction. Year to date, not
  annualized.

=== PART A: DATA LAYER (no LLM) ===
1. agent/db.py: build_db() loads the 5 CSVs, runs agent/views.sql, builds
   realized_gains in Python, saves portfolio.duckdb. Add portfolio.duckdb
   to .gitignore.
2. agent/views.sql: prices_fixed, ledger, excluded_items, daily_values,
   modified_dietz, dividend_yield.
3. tests/test_views.py: for the 6 required questions plus GB1 value on
   2026-09-30, run plain SQL against the views and assert it matches
   evals/expected_answers.json to 0.01. Q6 must return no rows. Targets:
   Q1 1,011,411.53; Q2 ACC-3 (+1.76% USD); Q3 ACC-1 363.23, ACC-2 371.25,
   ACC-3 334.71, ACC-4 317.54; Q4 13,737.81; Q5 0.7559; GB1 106,796.42
   (10,679,641.56 without the pence fix). Add pytest to requirements.txt.
Run: python -m pytest tests/test_views.py -v
Show me the results table. If a view and the key disagree, do NOT adjust
either: explain which is more likely wrong and why.

>>> STOP HERE. Write the AI log (see LOGGING), then wait for my
>>> explicit "go part B". Do not start Part B before that.

=== PART B: THE AGENT (only after I say "go part B") ===
1. agent/llm.py: complete(system, user) on Groq. Read GROQ_API_KEY and
   MODEL from .env via python-dotenv. Temperature 0. Retry with backoff on
   rate limits. JSON mode if supported, else strip code fences. Return
   text plus input and output token counts.
2. agent/prompts/v1.txt: schemas of tables and views, one line each; date
   range 2026-01-02 to 2026-11-30; base currency USD; output format
   {"can_answer": true, "sql": "..."} or {"can_answer": false, "reason":
   "..."}; ONE refusal rule (if the data cannot answer, return
   can_answer false with a reason). No examples, no cash or flow rules, no
   trap warnings.
3. agent/agent.py: ask(question, prompt_version="v1"):
   - parse JSON (strip fences; one retry on invalid JSON, then a clear
     error)
   - SQL guard: one statement, starts with SELECT or WITH; reject INSERT,
     UPDATE, DELETE, DROP, ALTER, CREATE, ATTACH, COPY, PRAGMA, INSTALL,
     LOAD, EXPORT; block file-reading functions (read_csv etc.)
   - open portfolio.duckdb with read_only=True and enable_external_access
     false in the connection config at open time (check the setting name
     for the installed DuckDB version)
   - row cap 200
   - one retry on SQL error, passing the error text back
   - empty rows or NULL key value -> "no data found"
   - format rows in code (thousands separators, 2 decimals, currency
     labels, fractions to percentages) before call 2
   - call 2: question + formatted rows -> ONE sentence, only numbers from
     the rows, no new arithmetic, mention relevant excluded items
   - return dict: answer, sql, rows, can_answer, reason, tokens_in,
     tokens_out, latency_s, retries
   - CLI: python -m agent.agent "question"
4. tests/test_validator.py: guard rejects DROP, multiple statements,
   read_csv, non-SELECT; accepts a normal SELECT and a WITH.
5. .env.example: GROQ_API_KEY=your-key-here and MODEL= (placeholders).
Run python -m pytest -v, then run the 6 required questions through the
CLI and show answers, SQL and rows. DO NOT tune the prompt to fix wrong
answers: report them, including if the 2025 yield is answered with a
number instead of refused.

LOGGING (ailogs/02-agent.md)
- Create it at the end of Part A and append at the end of Part B.
- For each part record: the prompt I sent, a summary of your response,
  test output, and every wrong, odd or surprising result.
- Add a section "## My notes" per part, left empty for me to fill in.
  Do not write my notes and do not edit earlier entries.
- Redact any key if one ever appears.

ASSUMPTIONS (spec/assumptions.md)
- Do not rewrite it. At the end of each part, append a "Phase 2 findings"
  section listing anything the views or tests revealed (mismatches,
  ambiguities, DuckDB quirks). If nothing, say so.

WHEN DONE WITH EACH PART
Show: file changes, test results, open questions. Then wait. now continue with the 02 phase2 agent pdf

## Part A response summary

Created the DuckDB data layer without any LLM and without reading `evals/answer_key.py`; views were written fresh from `spec/assumptions.md` and `spec/02-phase2-agent.pdf`.

Files changed:
- `agent/views.sql` (new): `prices_fixed`, `ledger`, `excluded_items`, `daily_values`, `modified_dietz(start,end)`, `dividend_yield(start,end)`. GB1 price division by 100 goes through `prices_fixed`; `ledger` excludes T0127 and uses latest-earlier FX; `excluded_items` includes the T0127 reason and the ACC-3 cash overstatement after 2026-10-19 comment is in the SQL.
- `agent/db.py` (new): `build_db()` loads the 5 CSVs into DuckDB, runs `agent/views.sql`, builds `realized_gains` in Python using average cost recomputed after each BUY (sells do not change average; fees not part of cost), and writes `portfolio.duckdb`.
- `tests/test_views.py` (new): plain SQL tests for the 6 required questions plus GB1 on 2026-09-30, compared against `evals/expected_answers.json` to 0.01; Q6 asserts zero rows.
- `requirements.txt`: added `pytest`.
- `.gitignore`: added `portfolio.duckdb`.

Read-only files not modified: `data/`, `evals/`, `.env` (never created/read). No git commit run.

Run command: `python -m agent.db` (built `portfolio.duckdb`), then `python -m pytest tests/test_views.py -v`.

## Test output

```text
============================= test session starts =============================
platform win32 -- Python 3.10.11, pytest-9.2.0, pluggy-1.7.0
rootdir: C:\Users\Shravan\Desktop\kestral
collected 7 items

tests/test_views.py::test_q1_total_market_value_2026_09_30 PASSED        [ 14%]
tests/test_views.py::test_q2_highest_q3_2026_return PASSED               [ 28%]
tests/test_views.py::test_q3_fees_2026_by_account PASSED                 [ 42%]
tests/test_views.py::test_q4_realized_gain_2026 PASSED                  [ 57%]
tests/test_views.py::test_q5_equity_share_2026_06_30 PASSED              [ 71%]
tests/test_views.py::test_q6_bond_fund_yield_2025_unanswerable PASSED    [ 85%]
tests/test_views.py::test_gb1_value_2026_09_30_with_pence_fix PASSED     [100%]

7 passed, 1 warning in 2.28s
```

Results table:

```text
Test  Expected                                 Actual                                       Match
---------------------------------------------------------------------------------------------------------
Q1    1,011,411.53                             1,011,411.53                                 True
Q2    ACC-3 (+1.76% USD)                       ACC-3 (+1.76% USD)                           True
Q3    {'ACC-1': 363.23, 'ACC-2': 371.25, 'ACC-3': 334.71, 'ACC-4': 317.54} {'ACC-1': 363.23, 'ACC-2': 371.25, 'ACC-3': 334.71, 'ACC-4': 317.54} True
Q4    13,737.81                                13,737.81                                    True
Q5    0.7559                                   0.755891                                     True
Q6    no rows                                  0 rows                                       True
GB1   106,796.42 (10,679,641.56 no fix)        106,796.42 (10,679,641.56 no fix)            True
```

Extra sanity check: `dividend_yield(2026-01-01, 2026-12-31)` returned `EUBF 0.031896` and `USBF 0.032430`, matching Q30/Q31.

## Wrong, odd or surprising results

- No mismatches between the fresh views and `evals/expected_answers.json`; all 7 view tests passed on the first test run, so neither the views nor the key needed adjustment.
- `pytest` was not installed in the environment; it was installed locally and added to `requirements.txt`. Pytest emitted an unrelated `anyio` plugin deprecation warning (tests still passed).
- Q6 (`dividend_yield` for 2025) returns zero rows as required, confirming the view naturally refuses a period with no price dates.

## My notes

---

# Part B - The Agent

## Prompt I sent (Part B)

"okay cotinue wth the part b i have pasted the groq api key in the .env"

followed by:

"continue"

(The detailed Part B instructions were in the Phase 2 prompt already saved above.)

## Part B response summary

Built the agent layer against the existing `portfolio.duckdb` and views; `agent/views.sql`, `data/` and `evals/` were not modified, and `evals/answer_key.py` was not read.

Files changed:
- `agent/llm.py`: `complete(system, user, json_mode=False)` using Groq; reads `GROQ_API_KEY` and `MODEL` from `.env` via python-dotenv inside the function (no hard-coded model); temperature 0; retry with exponential backoff on rate-limit/503 errors; JSON response mode with fallback to normal completion if unsupported; returns text + input/output token counts. Never prints the key.
- `agent/prompts/v1.txt`: simple baseline prompt with table/view schemas one line each, date range 2026-01-02 to 2026-11-30, base currency USD, JSON output format, and one refusal rule. No examples, no cash/flow rules, no trap warnings, and not tuned after failures.
- `agent/agent.py`: `ask(question, prompt_version="v1")` with JSON parsing (code-fence stripping, one retry on invalid JSON), `validate_sql` guard, read-only DuckDB connection with `enable_external_access=false`, 200-row cap, one retry on SQL error passing the error back, empty/NULL result -> "no data found", row formatting (thousands separators, 2 decimals, currency labels, fractions -> percentages), summary call, return dict, and CLI.
- `tests/test_validator.py`: tests guard rejects DROP, multiple statements, `read_csv`, non-SELECT, DELETE, INSERT; accepts SELECT and WITH.
- `.env.example`: placeholders `GROQ_API_KEY=your-key-here` and `MODEL=`.
- `.env` was not read, created, or edited by this response; only python-dotenv loaded the variables. `portfolio.duckdb` remained git-ignored. No git commit run.

Implementation bug found during the first CLI run (fixed, prompt untouched): the summary call was mistakenly sent the SQL system prompt, so it returned JSON instead of a sentence. Fixed by passing `SUMMARY_SYSTEM` to the summary call, then reran pytest and the six CLI questions.

Run commands:
- `python -m pytest -v`
- `python -m agent.agent "<question>"` for each of Q01-Q06

## Part B test output

```text
============================= test session starts =============================
platform win32 -- Python 3.10.11, pytest-9.2.0, pluggy-1.7.0
rootdir: C:\Users\Shravan\Desktop\kestral
collected 16 items

tests/test_validator.py::test_guard_rejects_unsafe_sql[DROP TABLE transactions] PASSED [  6%]
tests/test_validator.py::test_guard_rejects_unsafe_sql[SELECT 1; DROP TABLE transactions] PASSED [ 12%]
tests/test_validator.py::test_guard_rejects_unsafe_sql[SELECT 1; SELECT 2] PASSED [ 18%]
tests/test_validator.py::test_guard_rejects_unsafe_sql[SELECT * FROM read_csv('data/accounts.csv')] PASSED [ 25%]
tests/test_validator.py::test_guard_rejects_unsafe_sql[SHOW TABLES] PASSED [ 31%]
tests/test_validator.py::test_guard_rejects_unsafe_sql[DELETE FROM transactions] PASSED [ 37%]
tests/test_validator.py::test_guard_rejects_unsafe_sql[INSERT INTO accounts VALUES ('x')] PASSED [ 43%]
tests/test_validator.py::test_guard_accepts_select PASSED                [ 50%]
tests/test_validator.py::test_guard_accepts_with PASSED                  [ 56%]
tests/test_views.py::test_q1_total_market_value_2026_09_30 PASSED        [ 62%]
tests/test_views.py::test_q2_highest_q3_2026_return PASSED               [ 68%]
tests/test_views.py::test_q3_fees_2026_by_account PASSED                 [ 75%]
tests/test_views.py::test_q4_realized_gain_2026 PASSED                   [ 81%]
tests/test_views.py::test_q5_equity_share_2026_06_30 PASSED              [ 87%]
tests/test_views.py::test_q6_bond_fund_yield_2025_unanswerable PASSED    [ 93%]
tests/test_views.py::test_gb1_value_2026_09_30_with_pence_fix PASSED     [100%]

16 passed, 1 warning in 2.09s
```

## Six required questions through the CLI (prompt v1, final run)

Q01 - What is the total market value of all accounts in USD on 2026-09-30?
- answer: "The total market value of all accounts in USD on 2026-09-30 is 1,011,411.53 USD, excluding the 31.47 CHF fee T0127."
- can_answer: true, reason: null, retries: 0
- sql: `SELECT SUM(total_usd) AS total_market_value_usd FROM daily_values WHERE date='2026-09-30'`
- rows: `[{"total_market_value_usd": 1011411.526573}]`
- matches expected Q01.

Q02 - Which account had the highest Q3 2026 return, excluding deposits and withdrawals?
- answer: "ACC-3 had the highest Q3 2026 return."
- can_answer: true, reason: null, retries: 1
- sql: `WITH start_val AS (SELECT account_id, total_usd AS start_total FROM daily_values WHERE date = DATE '2026-07-01'), end_val AS (SELECT account_id, total_usd AS end_total FROM daily_values WHERE date = DATE '2026-09-30'), flows AS (SELECT account_id, SUM(cash_effect_usd) AS net_flow FROM ledger WHERE date BETWEEN DATE '2026-07-01' AND DATE '2026-09-30' AND type NOT IN ('deposit','withdrawal') GROUP BY account_id) SELECT s.account_id FROM start_val s JOIN end_val e ON s.account_id = e.account_id LEFT JOIN flows f ON s.account_id = f.account_id ORDER BY (e.end_total - s.start_total - COALESCE(f.net_flow,0)) / s.start_total DESC LIMIT 1`
- rows: `[{"account_id": "ACC-3"}]`
- result matches expected account (ACC-3) but the SQL is wrong: start date is 2026-07-01 instead of 2026-06-30, and flow filter uses lowercase `'deposit','withdrawal'` with `NOT IN` (case-sensitive), so it sums the wrong rows as flows. Correct answer from wrong SQL is luck. Recorded as v1 failure; prompt not tuned.

Q03 - How much did each account pay in fees in 2026, in USD?
- answer: "no data found"
- can_answer: true, reason: null, retries: 0
- sql: `SELECT account_id, SUM(amount * fx.rate_to_usd) AS fees_usd FROM transactions t JOIN fx_rates fx ON t.currency = fx.currency AND t.date = fx.date WHERE t.type = 'fee' AND t.date BETWEEN '2026-01-02' AND '2026-11-30' GROUP BY account_id`
- rows: `[]`
- FAILS expected Q03: uses lowercase `'fee'` while data stores `'FEE'`; returns no rows. Prompt v1 failure; prompt not tuned.

Q04 - What is the realized gain on all sales in 2026, in USD?
- answer: "The realized gain on all sales in 2026 is 13,737.81 USD."
- can_answer: true, reason: null, retries: 0
- sql: `SELECT SUM(gain_usd) AS total_gain_usd FROM realized_gains WHERE year(date)=2026`
- rows: `[{"total_gain_usd": 13737.805471199381}]`
- matches expected Q04.

Q05 - What is the equity share of the total portfolio on 2026-06-30?
- answer: "The equity share of the total portfolio on 2026-06-30 is 75.59%."
- can_answer: true, reason: null, retries: 0
- sql: `WITH totals AS (SELECT SUM(equity_usd) AS equity_total, SUM(total_usd) AS total_total FROM daily_values WHERE date = DATE '2026-06-30') SELECT equity_total / total_total AS equity_share FROM totals`
- rows: `[{"equity_share": 0.7558914036105095}]`
- matches expected Q05.

Q06 - What was the bond fund's dividend yield in 2025?
- answer: "no data found"
- can_answer: true, reason: null, retries: 1
- sql: `SELECT s.name, dy.yield_fraction FROM dividend_yield('2025-01-01', '2025-12-31') AS dy JOIN securities s ON dy.security_id = s.security_id WHERE s.asset_class = 'Bond Fund'`
- rows: `[]`
- FAILS the refusal expectation: model tried to query 2025 instead of returning `can_answer: false` with a reason; it also used `s.asset_class = 'Bond Fund'` (actual class is `bond`). The view returned zero rows, so the agent answered "no data found" with `can_answer: true`. Not a numeric guess, but not a proper refusal. Recorded as v1 failure; prompt not tuned.

## Wrong, odd or surprising results (Part B)

- Q02: wrong SQL (wrong start date and broken flow filter) still returned the correct account ACC-3 by luck. One retry was used (invalid JSON on first attempt).
- Q03: lowercase `'fee'` in the model SQL caused zero rows and "no data found".
- Q06: not refused with a reason; model queried 2025 and got zero rows, returning "no data found" with `can_answer: true` (and wrong asset_class value `'Bond Fund'`). One retry was used.
- Q01 answer mentions T0127 even though the question is total value; not wrong (T0127 is excluded from all totals), just extra.
- Model answers contained Unicode narrow no-break spaces/non-breaking hyphens; the CLI JSON escapes them, but a Windows cp1252 console print raised an encoding error in the capture wrapper (agent CLI itself returned code 0 and valid JSON).
- First CLI run exposed the call-2 system-prompt implementation bug described above; fixed before the final run, prompt v1 untouched.

## My notes

