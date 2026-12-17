# 03 - Eval harness (Phase 3)

## Prompt I sent (Phase 3 instructions)

Read spec/assumptions.md, spec/03-phase3-evals.pdf, evals/expected_answers.json,
ailogs/02-agent.md and the ask() signature in agent/agent.py first.

CONTEXT
Phase 3 of a take-home: the eval harness. It runs every question in
expected_answers.json through the agent, scores it, and records accuracy, latency and
cost. Part A builds the harness and runs prompt v1 only. Part B writes prompt v2 from
the failures actually observed. Do not start Part B until I say "go part B".

GLOBAL RULES
- Never run 'taste push'. Never create, read or commit a real .env.
- Do not run git commit. I commit myself.
- Do not modify data/, agent/views.sql, agent/db.py, agent/llm.py,
  agent/prompts/v1.txt, evals/answer_key.py or evals/expected_answers.json.
  Prompt v1 is frozen.
- Windows shell: do not rely on 'make'. The primary command is plain python.
- Do not hard-code any model name, price or key. The model comes from .env MODEL.
- Keep every file small and readable; I must edit it by hand live.

=== PART A: HARNESS + v1 BASELINE ===
STEP 1 - inspect before coding. Open evals/expected_answers.json and tell me its exact
shape: the fields of an entry, and how these are stored: a by-account answer, a single
number, a text answer (like ACC-3), and an unanswerable entry. Report, do not assume.

STEP 2 - evals/configs.yaml with two runs, v1 and v2. Each run: name, prompt version,
and a delay_s between questions. The model is read from .env MODEL, never from this
file. Add price_in_per_m and price_out_per_m (USD per 1M tokens) as TODO placeholders
that I fill from Groq's pricing page. If blank, print n/a for cost, never guess.

STEP 3 - evals/run_evals.py. Scoring constants at the top, commented:
- Answerable numeric: pass if the expected number is found in the raw returned rows
  within tolerance: amounts abs diff <= 0.01, fractions (returns, shares, yields)
  abs diff <= 0.0001. Compare rows, not the sentence.
- By-account answers: every expected (account, value) pair must be found.
- Text answers (such as the top account): expected string must be in the first row.
- Unanswerable (answerable=false): PASS only if can_answer is false. If the agent
  returns can_answer true with "no data found", mark FAIL and flag partial. If it
  returns a number, mark FAIL and flag confident_wrong.
- Any exception = FAIL, recorded with the error; the run continues.
- Separate from accuracy, record sentence_faithful: every number in the one-line
  answer (thousands separators removed) must appear in the formatted rows.
- Separate from accuracy, record views_used (tables/views named in the SQL). For
  returns, gains and yield categories, flag right_answer_wrong_path when a passing
  answer did not use modified_dietz, realized_gains or dividend_yield respectively.
Per question record: id, category, passed, flags, can_answer, sql, rows, answer,
tokens_in, tokens_out, latency_s, retries, cost_usd, error.
Per run record: run name, prompt version, exact MODEL id, run date, git commit hash,
prices used.
Flags: python evals/run_evals.py --run v1 | --run all | --limit N. A rate-limit failure
after retries is recorded and the run continues. Sleep delay_s between questions.
Outputs: evals/results/<run>_<date>.json and evals/results.md with one table: run,
prompt, model, accuracy overall, accuracy by category, partial and confident_wrong
counts, avg latency, p95 latency, avg cost per question, avg tokens in/out,
sentence_faithful %, wrong-path count. Add 'eval' to the Makefile as a convenience.

STEP 4 - tests/test_scoring.py: unit tests for the scoring function with no LLM:
number within and outside tolerance, by-account match, text match, unanswerable
refusal pass, unanswerable "no data found" fail, exception fail.

Run python -m pytest -v, then python evals/run_evals.py --run v1. Show the table and a
list of every failed question with its category, flags, SQL and a one-line guess at
the cause. Do NOT edit any prompt. Write the AI log (see LOGGING), then
>>> STOP and wait for "go part B".

=== PART B: PROMPT v2 (only after I say "go part B") ===
I will give you my failure notes. Create agent/prompts/v2.txt as v1 plus ONLY changes
that trace to an observed failure. For each change, add a row to the v2 change log in
ailogs/03-evals.md: failure ids -> cause -> exact v2 text added. No change without a
failure id. Worked examples must use different dates, accounts and wording from the
questions in expected_answers.json. Do not copy eval questions into the prompt.
Then run python evals/run_evals.py --run all, regenerate evals/results.md, and show me
the table with v1 and v2 side by side, and which questions changed status either way
(including any that got worse). Do not tune further. Wait.

LOGGING (ailogs/03-evals.md)
- Create at the end of Part A, append at the end of Part B.
- Record: the prompt I sent, a summary of your response, test output, the v1 failure
  list, the v2 change log, and anything odd.
- Add an empty "## My notes" section per part. Do not write my notes and do not edit
  earlier entries. Redact any key.

ASSUMPTIONS (spec/assumptions.md)
- Do not rewrite it. Append a "Phase 3 findings" section: scoring rules used,
  tolerances, anything the data or harness revealed. If nothing, say so.

WHEN DONE WITH EACH PART
Show: file changes, test results, open questions. Then wait.

## Part A response summary

Step 1 shape report from `evals/expected_answers.json`:
- 37 entries total. 33 answerable=true, 4 answerable=false.
- Fields: every entry has `id, question, category, answerable, expected, unit, note`. The 4 unanswerable entries also have `reason`; `expected` and `unit` are null for them.
- Expected types: 19 floats, 13 dicts, 4 nulls, 1 string.
- Units: USD (22), ratio (9), account_id (1), mixed: local currency and USD (1), null (4).
- By-account answers are dicts keyed by account id (for example Q03/Q08-Q11/Q13/Q15/Q17/Q23/Q25/Q26, plus USBF/EUBF in Q21); Q33 is a nested dict (`without_t0127` / `with_t0127`).
- Single number: a float such as Q01 = 1011411.53, or a ratio float such as Q05 = 0.755891.
- Text answer: Q02 has `"expected": "ACC-3"` with unit `account_id`.
- Unanswerable: Q06/Q34/Q35/Q36 have `answerable: false`, `expected: null`, `unit: null`, and a `reason`.

Files changed:
- `evals/configs.yaml`: two runs (v1, v2) with prompt versions, delay_s, and blank TODO price placeholders; model comes from `.env MODEL`.
- `evals/run_evals.py`: harness, scoring constants, SQL-guard-aware views flagging, sentence_faithful, JSON + Markdown output, `--run v1|v2|all` and `--limit N`.
- `tests/test_scoring.py`: 9 unit tests with no LLM.
- `Makefile`: added `eval` convenience target.
- `evals/results/v1_2026-12-16.json`, `evals/results.md`: generated results.
- Read-only files untouched; no prompt edited; no git commit; no `.env` read.

Run commands:
- `python -m pytest -v`
- `python evals/run_evals.py --run v1`
- Smoke test: `python evals/run_evals.py --run v1 --limit 1` (used before full run; overwritten by full run)

## Part A test output

```text
25 passed, 1 warning in 1.74s
```

Full v1 results table:

```text
| run | prompt | model | accuracy overall | accuracy by category | partial | confident_wrong | avg latency (s) | p95 latency (s) | avg cost per question (paid-tier est.) | avg tokens in/out | sentence_faithful % | wrong-path count |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 | v1 | openai/gpt-oss-20b | 24/37 (64.9%) | allocation: 4/4 (100%); bond_funds: 3/4 (75%); cash: 2/2 (100%); fees: 1/3 (33%); flows: 0/3 (0%); income: 3/5 (60%); realized_gain: 2/2 (100%); returns: 1/4 (25%); unrealized_gain: 0/1 (0%); valuation: 8/9 (89%) | 2 | 0 | 11.906 | 21.183 | n/a | 755.0/819.4 | 13.5% | 1 |
```

Run metadata: date `2026-12-16`, model `openai/gpt-oss-20b`, git commit `3c43f02ac842ee236608711b4172c8e0cb739132`, prices `null/null`.

## v1 failure list (13 of 37)

- **Q06** - category `bond_funds` - flags `['partial']`
  - answer: "no data found"; can_answer=true; SQL: `SELECT d.security_id, s.name, d.yield_fraction FROM dividend_yield('2025-01-01','2025-12-31') d JOIN securities s ON d.security_id = s.security_id WHERE s.asset_class LIKE 'Bond%'`
  - cause: model queried 2025 instead of refusing with `can_answer: false`; view returned no rows -> "no data found" partial.
- **Q16** - category `income` - flags `['error']`
  - answer: null; error: `RateLimitError: Error code: 429 ... requests per minute (RPM): Limit 10 ...`
  - cause: Groq 429 rate limit after retries; recorded and the run continued.
- **Q17** - category `income` - flags `[]`
  - answer: "no data found"; SQL filters `t.type = 'interest'` lowercase
  - cause: lowercase type filter matches nothing (data stores `INTEREST`).
- **Q22** - category `unrealized_gain` - flags `[]`
  - answer: 10,404,575.87 USD; SQL used raw `prices.close` and per-security cost from ledger
  - cause: wrong price view (missed GB1 pence fix `prices_fixed`) and cost basis aggregated by security instead of per account+security average cost.
- **Q24** - category `returns` - flags `[]`
  - answer: ACC-4 Q3 return -7.20%; SQL: `modified_dietz('2026-07-01'::DATE,'2026-09-30'::DATE)`
  - cause: wrong start date (`2026-07-01` instead of `2026-06-30`).
- **Q25** - category `returns` - flags `[]`
  - answer: Q3 returns across accounts; SQL: `modified_dietz(DATE '2026-07-01', DATE '2026-09-30')`
  - cause: same wrong start date; all four returns off.
- **Q26** - category `returns` - flags `[]`
  - answer: local Q3 returns; SQL: `modified_dietz(DATE '2026-07-01', DATE '2026-09-30')`
  - cause: same wrong start date.
- **Q27** - category `flows` - flags `[]`
  - answer: "no data found"; SQL filters `type='deposit'` lowercase
  - cause: lowercase type filter matches nothing.
- **Q28** - category `flows` - flags `[]`
  - answer: "no data found"; SQL filters `t.type = 'withdrawal'` lowercase
  - cause: lowercase type filter matches nothing.
- **Q29** - category `flows` - flags `[]`
  - answer: net external flows 440,990.56 USD; SQL sums all `ledger.cash_effect_usd` with no type filter
  - cause: summed all transactions instead of DEPOSIT and WITHDRAWAL only.
- **Q32** - category `valuation` - flags `[]`
  - answer: 10,679,641.56 USD; SQL uses raw `prices.close` for GB1
  - cause: missed GB1 pence fix (`prices_fixed` divides by 100); 100x too high.
- **Q33** - category `fees` - flags `[]`
  - answer: 89,568.97 local / 94,925.65 USD; SQL uses `type='T0127'` and sums all ACC-3 rows for "others"
  - cause: treated txn_id as a type and did not filter FEE / dates correctly.
- **Q36** - category `fees` - flags `['partial']`
  - answer: "no data found"; SQL uses `type='T0127'` (wrong: T0127 is txn_id) -> no rows
  - cause: did not refuse; queried ledger with wrong filter and returned no data found with can_answer=true.

## Odd / surprising results (Part A)

- Q02 passed (ACC-3 text in first row) but was flagged `right_answer_wrong_path`: wrong SQL (start 2026-07-01, lowercase flow filter) matched by luck.
- Q34 and Q35 (unanswerable) passed with proper can_answer=false refusals; Q06 and Q36 failed as partials.
- `sentence_faithful` was only 13.5% (5/37: Q06, Q17, Q27, Q28, Q36). Many model answers mention dates or excluded-item numbers not present in the formatted rows, so the literal number-token check flags them.
- A scoring bug caught during the smoke test: `right_answer_wrong_path` was initially raised when no required view applied (flag check used `None not in views`). Fixed before the full run; scoring tests rerun.
- Full run needed retries on Q06, Q24, Q26; Q16 hit a rate-limit error after retries (recorded, run continued). `delay_s` was 2s and Groq reported 10 RPM.
- Cost is `n/a` everywhere because `configs.yaml` prices are intentionally blank TODO placeholders.
- No view/data mismatches; all 25 tests pass.

## My notes

---

# Part B - Prompt v2

## Prompt I sent (Part B)

"go for part b"

## v2 change log

| Failure ids | Cause | Exact text added to v2 |
|---|---|---|
| Q06 | Queried 2025 instead of refusing | `- If a question needs dates before 2026-01-02 or after 2026-11-30, return can_answer false with a reason.` |
| Q17, Q27, Q28 | Lowercase `type` filters matched no rows | ``- Transaction type values are uppercase: DEPOSIT, BUY, SELL, DIVIDEND, INTEREST, FEE, WITHDRAWAL. Use these exact values when filtering on `type`.`` |
| Q29 | Summed all ledger effects instead of only external flows | `- External flows are only DEPOSIT and WITHDRAWAL; dividends, interest and fees are not external flows.` |
| Q33, Q36 | Treated T0127 as a `type`; did not know `ledger` excludes it | ``- `ledger` excludes T0127. T0127 is the excluded 31.47 CHF fee in ACC-3 and is a `txn_id` in `excluded_items`, not a `type` value.`` |
| Q22, Q32 | Used raw `prices.close`; missed GB1 pence pricing | ``- GB1 is quoted in pence. Use `prices_fixed.close_local` for prices in valuation logic; it divides GB1 by 100. Do not use raw `prices.close` for valuation.`` |
| Q02 (wrong-path flag), Q24, Q25, Q26 | Wrong/path-skipped Modified Dietz usage; wrong start date | ``- For return questions, use `modified_dietz(start_date, end_date)` and read `return_usd` or `return_local` (fractions). Pass the close of the day before the period as `start_date` and the last day of the period as `end_date`.`` |
| Q22 | Wrong cost basis + pence price in unrealized gain | ``- Unrealized gain is calculated per account and security as units held times current adjusted close minus units held times average cost. Average cost is per account and security, recomputed after each BUY and unchanged by sells, fees excluded. Use `prices_fixed` for the current adjusted close.`` |
| Q16 | Rate-limit error, not a prompt failure | No prompt change |

## Run attempt and blocker

- Command run: `python evals/run_evals.py --run all`
- Result: blocked by Groq free-tier rate limit: `RateLimitError 429 ... requests per day (RPD): Limit 100, Used 100`.
- v1 during this attempt: 2/37 passed, 34 questions hit `RateLimitError`; v2: 0/37 passed, all 37 `RateLimitError`.
- The attempt overwrote `evals/results/v1_2026-12-16.json` and wrote `evals/results/v2_2026-12-16.json` with rate-limit errors, so `evals/results.md` now shows the failed/quota-limited run, not a valid v1-vs-v2 comparison.
- Earlier clean Part A v1 baseline in this log was 24/37 (64.9%).
- Reason: 37 questions x 2 LLM calls x 2 runs = 148 requests; Groq free-tier RPD is 100. Need a quota reset, paid tier/additional key, or another model decision before a valid `--run all` comparison can be produced.
- No prompt tuning was done after seeing the failed run.

## Part B retry results (with the two separate keys)

- Ran `python evals/run_evals.py --run v1` with key 1 -> v1 23/37 (62.2%), saved `evals/results/v1_2026-12-16.json`.
- Ran `python evals/run_evals.py --run v2` with key 2 -> v2 31/37 (83.8%), saved `evals/results/v2_2026-12-17.json` (local date rolled over during the run).
- v1 failure ids: Q03, Q06, Q16, Q17, Q22, Q24, Q25, Q26, Q27, Q28, Q29, Q32, Q33, Q36.
- v2 failure ids: Q02, Q06, Q21, Q22, Q33, Q36.
- FIXED (v1 fail -> v2 pass): Q03, Q16, Q17, Q24, Q25, Q26, Q27, Q28, Q29, Q32.
- WORSE (v1 pass -> v2 fail): Q02, Q21.
- v2 rate-limit errors after retries: Q22, Q33. v2 partials: Q06, Q36. confident_wrong=0; wrong-path count=0.
- v2 Q02 regression: SQL used `daily_values`/`ledger` instead of `modified_dietz` and had wrong flow logic; picked ACC-1.
- v2 Q21 regression: filtered `securities.name IN ('USBF','EUBF')` instead of `security_id`, returned no rows.
- v1 Q03 failed lowercase `type='fee'`; v1 Q06 hit RateLimitError.
- Keys were used only as process environment variables and were not written to any repo file or log.
- No further prompt tuning was done after the run.

## Known gap (v2, not fixed)

- The two v2 `no data found` partial failures are Q06 (2025 date) and Q36 (CHF conversion).
- Q06: v2 has the date-range refusal rule, but the model still queried 2025 and returned no data found.
- Q36: needs CHF conversion; v2's date-range rule does not cover it. This is a known gap. Any rule added to fix it would be v3 and has not been measured.

## Retry reconciliation and pricing

- Reran Q22 and Q33 for v2 after Groq 429 errors using the second API key; saved `evals/results/retries_2026-12-17.json`.
- Q22 passed (6,266.5934 USD unrealized gain; flags []). Q33 ran but still failed scoring: it reported 341.97 local / 366.18 USD "with T0127" instead of separate EUR and CHF with USD null.
- Reconciled v2: 32/37 (86.5%); raw run was 31/37 (83.8%).
- Filled `evals/configs.yaml` prices from Groq's official model page: input $0.17 / output $0.36 per 1M tokens. Updated recorded `prices` and `cost_usd` fields from stored token counts; `evals/results.md` now reports avg cost $0.000437/q (v1) and $0.000529/q (v2).
- Filled the README analysis with verified numbers; 37 tests pass.

## My notes

- Q02 regression: v1 passed by luck with wrong SQL (start date 2026-07-01, lowercase flow filter). v2 corrected the start date to 2026-06-30 but still did not call `modified_dietz`; it wrote its own `daily_values`/`ledger` SQL and kept the inverted flow filter (`type NOT IN ('DEPOSIT','WITHDRAWAL')`), so it picked ACC-1. The "use modified_dietz" note did not prevent free-form SQL.
- Q21 regression: v2 filtered `securities.name IN ('USBF','EUBF')` instead of using `security_id`; the actual names are full fund names, so no rows matched and the agent returned "no data found". Not caused by an added rule; the model picked the wrong column.
