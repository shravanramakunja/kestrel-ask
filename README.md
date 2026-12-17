# Kestrel: Ask My Portfolio

Kestrel answers plain-English questions about a multi-account, multi-currency portfolio. The model writes SQL; DuckDB does the arithmetic; every answer shows the SQL and raw rows behind it.

## Run it

Setup from a clean clone: **5 PowerShell commands** (after editing `.env`):

```powershell
git clone <repo-url> kestrel
Set-Location kestrel
Copy-Item .env.example .env
# edit .env: set GROQ_API_KEY and MODEL; never commit .env
python -m pip install -r requirements.txt
python -m agent.db
Set-Location web
npm install --include=dev
Set-Location ..
```

Local demo only: API binds `127.0.0.1`, no auth. Run in two terminals:

```powershell
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

```powershell
Set-Location web; npm run dev
```

Open `http://localhost:5173`; docs at `http://127.0.0.1:8000/docs`. Evals and tests:

```powershell
python evals/run_evals.py --run all
python -m pytest -v
```

`--run all` uses `GROQ_API_KEY` for v1 and `GROQ_API_KEY_V2` for v2 when set.

## 1. Hand-check of one answer

Question: **“What is the realized gain on all sales in 2026, in USD?”** Agent answer: **$13,737.81** (row: `total_gain_usd = 13737.805471`).

From `realized_gains` (USD): T0084 -173.80, T0092 -836.49, T0094 5,075.14, T0103 987.90, T0116 254.80, T0126 6,697.42, T0128 1,732.83; sum **13,737.8055 → 13,737.81**.

T0126 (ACC-1, US3): buys 91 + 111 + 174 = 376 units for 19,790.68 + 26,355.84 + 43,463.46 = 89,609.98, average 238.3244. Selling 127 costs 127 × 238.3244 = 30,267.20 against proceeds 36,964.62: gain **6,697.42 USD**. Matches.

## 2. Why returns must exclude deposits ($50k example)

ACC-1's real 2026-06-30 value is `V_start = $215,982.02`. Hypothetical: no market gain and a **$50,000 deposit on 2026-09-29**, one day before quarter-end: `V_end = $265,982.02`. `D = 92`, `d = 91`, weight `(92 - 91)/92 = 0.0108696`.

- Naive: `265,982.02 / 215,982.02 - 1 = 23.15%`.
- Modified Dietz: `(265,982.02 - 215,982.02 - 50,000) / (215,982.02 + 0.0108696 × 50,000) = 0 / 216,525.50 = 0.00%`.

Naive treats the deposit as profit; Modified Dietz removes the external flow and weights it by time invested. Only `V_start` is real.

## 3. Where the agent fails most

| Category | v1 | v2 (reconciled) |
|---|---|---|
| **Overall** | **23/37 (62.2%)** | **32/37 (86.5%)** |
| allocation | 4/4 | 4/4 |
| bond_funds | 3/4 | 2/4 |
| cash | 2/2 | 2/2 |
| fees | 0/3 | 1/3 |
| flows | 0/3 | 3/3 |
| income | 3/5 | 5/5 |
| realized_gain | 2/2 | 2/2 |
| returns | 1/4 | 3/4 |
| unrealized_gain | 0/1 | 1/1 |
| valuation | 8/9 | 9/9 |

v2 fixed 10 questions (`Q03, Q16, Q17, Q24–Q29, Q32`) and regressed two (`Q02`, `Q21`). The worst reconciled category is **fees (1/3, 33%)**, driven by T0127's separate CHF amount and missing FX refusal (Q33, Q36). Next is **bond_funds (2/4)**: Q06 fails to refuse 2025 and Q21 regressed by filtering `securities.name` instead of `security_id`. Fix: explicit missing-FX/refusal rules and schema/column guidance—this would be a **v3**, not yet measured.

Honest caveats:
- One run per prompt at temperature 0; one question is 2.7 points.
- v2 was written from v1 failures on the same 37 questions, so part of the gain is in-sample.
- Two raw v2 failures were Groq 429 rate limits (Q22, Q33); rerun: Q22 passed, Q33 still failed (raw 31/37 → reconciled 32/37).
- Q02 is required and still fails under v2: it skipped `modified_dietz` and inverted the flow filter, picking ACC-1; v1 passed with wrong SQL by luck.
- Q06's prompt rule did not make the model refuse; a code-level date check is the proper fix, not built (would tune on the test set).
- T0127 is excluded from ACC-3 cash, so balances after 2026-10-19 are overstated by that fee.
- Right-answer-wrong-path: v1 = 1 (Q02), v2 = 0.
- Paid-tier estimate (Groq $0.17 in / $0.36 out per 1M tokens): avg cost $0.000437/q (v1), $0.000529/q (v2); avg latency 12.00s vs 11.95s.

## 4. Data oddities and assumptions

- **GB1 is in pence:** every price goes through `prices_fixed`, which divides its close by 100.
- **T0127 is 31.47 CHF in EUR account ACC-3:** no CHF rate exists; excluded from USD/local totals and flagged; ACC-3 cash is overstated after 2026-10-19.
- **Only 2026-01-02 to 2026-11-30 exists:** 2025 questions are unanswerable.
- **Dividend yield:** dividends (USD at payment-date FX) / average month-end holding value (USD at month-end FX), 11 month-ends Jan 30–Nov 30; year-to-date, not annualized, including pre-purchase zero-value month-ends. USBF 3.243%, EUBF 3.190%; 2025 unanswerable.
- **Bond funds:** USBF and EUBF are reported separately.
- **Market value includes cash:** securities plus each account's cash; Modified Dietz external flows are DEPOSIT/WITHDRAWAL only; average cost is per account+security, recomputed after each BUY (sells don't change it); dividends/interest/fees count as performance.

## With another week

- Put Q06's date-range refusal in code, measure it as v3, and add missing-FX refusal support (Q33/Q36).
- Add an `unrealized_gain(as_of)` view so Q22 needs no free-form average-cost SQL.
- Add schema/column notes and stricter view use to reduce Q02/Q21-style wrong SQL.
- Broaden the eval set, re-run with more quota; complete browser acceptance and clean-clone testing.

## AI disclosure

Built with Command Code and Claude. Full logs are in /ailogs.
