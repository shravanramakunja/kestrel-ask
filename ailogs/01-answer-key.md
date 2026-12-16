# 01 - Independent answer key (Phase 1)

## Prompt (initial task)

Read spec/00-brief.pdf, spec/briefspec.pdf and spec/assumptions.md first.

Context: take-home project, an agent that answers questions about an investment portfolio. We are in Phase 1: the independent answer key. Do not write agent code, do not call any LLM, do not touch agent/, api/ or web/, and do not modify the CSVs in data/. Never run 'taste push'.

Task: write evals/answer_key.py in plain Python + DuckDB. It reads data/*.csv and writes evals/expected_answers.json.

STEP 1 - VERIFY THESE FACTS FROM THE DATA before using them (report what you find; if any is wrong, tell me and use what the data shows):
a) Amounts are always positive. Cash effect by type: DEPOSIT, SELL, DIVIDEND, INTEREST are inflows; BUY, WITHDRAWAL, FEE are outflows. Check that no account's running cash goes negative.
b) For every BUY/SELL, amount equals units x same-day close in the security's currency, EXCEPT GB1, whose prices are quoted in pence (e.g. T0046: 98124.38 GBP / 7247 units = 13.54, but close = 1354). Rule: GB1 price in GBP = close / 100. Apply it everywhere a GB1 price is used. Confirm GB1 is the only security with this issue.
c) Transaction currency equals the account currency, except T0127 (31.47 CHF fee in ACC-3, a EUR account). fx_rates has no CHF.
d) Data runs 2026-01-02 to 2026-11-30 only (business days). fx_rates and prices share the same dates.

STEP 2 - DEFINITIONS (commented constants at the top of the file):
- Base currency USD. FX = rate_to_usd on the relevant date; if the date has no rate, use the latest earlier date.
- Market value on a date = units held x close (GB1: close/100) x FX, PLUS each account's cash balance x FX. Units and cash include all transactions up to and including that date.
- Realized gain = proceeds - average cost of units sold, per account and security, average cost recomputed after each BUY (units sold do not change the average). Compute in local currency, convert to USD at the sale date's FX. Fees are not part of cost.
- Unrealized gain = market value of units held - their average cost (USD at the valuation date's FX).
- Return = Modified Dietz in USD on total account value (securities + cash). External flows = DEPOSIT and WITHDRAWAL only (withdrawals negative), each converted to USD at its own date's FX. Start value = close of the day before the period; V_end = close of the last day. D = days from start date to end date; d_i = days from start date to the flow date; w_i = (D - d_i)/D. For Q3 2026: start 2026-06-30, end 2026-09-30. Dividends, interest and fees count as performance. Also report the local-currency return as a side note, since FX moves affect EUR and GBP accounts.
- Equity share = equity market value / total market value of all accounts INCLUDING cash. Also report the share excluding cash.
- Dividend yield = dividends received in the period / average market value of that holding over the period (average of month-end values from the first to the last month-end in the period). The 2025 version is unanswerable (no 2025 data). Add an answerable 2026 version for USBF and EUBF separately.
- T0127 (CHF fee): exclude from all USD totals and report it as a flagged item. For "fees by account", give ACC-3 total with and without it, in local currency and USD.
- "Bond fund" = USBF and EUBF, reported separately.

STEP 3 - QUESTIONS in expected_answers.json (20+). Include the 6 required: (1) total market value of all accounts in USD on 2026-09-30; (2) which account had the highest Q3 2026 return excluding deposits and withdrawals; (3) fees paid in 2026 by account; (4) realized gain on all sales in 2026; (5) equity share of total portfolio on 2026-06-30; (6) bond fund dividend yield in 2025 (answerable=false, reason: no 2025 data). Add 14+ more: per-account balances on several dates, cash balance by account, dividend and interest totals by account, bond share, unrealized gain on a date, realized gain by account, a single-account Modified Dietz return for another period, total deposits and withdrawals, the 2026 bond fund yields, a GB1-specific value question (tests the pence issue), and 2-3 more unanswerable ones (anything in 2025, after 2026-11-30, or needing CHF conversion). Each entry: id, question, category, answerable, expected value, unit, and a note on how it was computed. For unanswerable ones, give the reason.

STEP 4 - VERIFY. Compute each of the 6 required answers two ways (a SQL version and a plain Python loop) and assert they match to 0.01. Print a table with both results. Also print the GB1 market value on 2026-09-30 with and without the pence correction.

STEP 5 - add a 'key' target to the Makefile that runs the script.

When done, show me the file changes, the verification table, the Step 1 findings, and every assumption you were unsure about. Wait for my review.

## Key assistant response (Phase 1)

Created evals/answer_key.py (37 questions; includes the 6 required and 4 unanswerable entries), generated evals/expected_answers.json, added the Makefile key target, and added duckdb to requirements.txt. Step 1 facts verified:
- All transaction amounts positive; running cash never negative (min: ACC-1 6,456.19; ACC-2 12,056.26; ACC-3 8,077.99; ACC-4 7,014.45).
- BUY/SELL amounts match units x close for all non-GB1 securities; GB1 is the only pence-quoted security (ratio 0.01 vs close; GBP price = close/100).
- Only currency mismatch is T0127: 31.47 CHF fee in ACC-3 (EUR); fx_rates has USD/EUR/GBP only.
- Prices and fx_rates share 237 dates, 2026-01-02 to 2026-11-30, all weekdays. Transactions start 2026-01-07.

Verification output (SQL vs Python loop):
- Q1 total market value 2026-09-30: 1,011,411.5266 vs 1,011,411.5266 (OK)
- Q2 highest Q3 return: ACC-3 vs ACC-3 (OK)
- Q3 2026 fees by account USD: ACC-1 363.23, ACC-2 371.25, ACC-3 334.71, ACC-4 317.54 (OK; T0127 excluded)
- Q4 realized gain all 2026 sales: 13,737.8055 vs 13,737.8055 (OK)
- Q5 equity share 2026-06-30 including cash: 0.755891 vs 0.755891 (OK)
- Q6 2025 bond fund dividend yield: unanswerable (no 2025 rows) vs unanswerable (OK)
- GB1 market value 2026-09-30: 106,796.42 USD with pence correction vs 10,679,641.56 USD without.

## Review / user feedback (saved verbatim)

update the taste.md rules and check these The numbers hold up. I recomputed the six required answers in a separate pure-Python script, with no DuckDB and no code from the tool, and every one matches:

Question	Tool	My recomputation
Q1 total value, 2026-09-30	$1,011,411.53	$1,011,411.5266
Q2 Q3 returns (USD)	ACC-1 -3.20%, ACC-2 -6.51%, ACC-3 +1.76%, ACC-4 -8.17%	-3.198%, -6.509%, +1.763%, -8.175%
Q3 fees (USD)	363.23 / 371.25 / 334.71 / 317.54	identical
Q4 realized gain	$13,737.81	$13,737.8055
Q5 equity share, 6/30	0.7559	0.755891

The tool's own SQL-versus-Python check proved less than it looks, since the same tool wrote both. My script uses the same definitions, so it confirms the arithmetic but not that the definitions are the right ones. Q2 is robust to the choice you'd most likely be asked about: ACC-3 also has the highest return in local currency (-1.13% against about -3.2% for ACC-1 and ACC-4), so it wins either way.

Phase 0 problems the tool exposed
spec/assumptions.md is empty (0 bytes), and requirements.txt was empty until the tool added duckdb. Fill both in. Add the six findings plus GB1 priced in pence.
spec/briefspec.pdf doesn't exist. The tool says 00-brief.pdf contains the briefspec content. If you saved briefspec.pdf over the original brief, you've lost the original. Open 00-brief.pdf to check. If it's wrong, restore the original from the project files as 00-brief.pdf and put briefspec.pdf beside it.
make isn't available in your shell, so make check and make key won't run for you. The brief wants one command to rerun the evals, and a reviewer on Windows may have the same problem. Make a plain Python command the primary one (for example python evals/run_evals.py) and keep the Makefile as a convenience.

Judgment calls to decide or document
The 2026 dividend yield is not annualized. It covers about 11 months (3.24% for USBF, 3.19% for EUBF), and the denominator includes zero-value month-ends from before each fund was bought. Either label it "year to date, not annualized" or annualize it, and decide whether to drop the pre-purchase months. The required 2025 question is unanswerable, so this only affects the extra eval questions.
T0127 is excluded from ACC-3's cash, so ACC-3's cash is overstated by that fee after 2026-10-19. None of the six required answers is affected, since the latest required date is 9/30, but balances on later dates are. Write this in the README.
The "another period" return question is weak. ACC-1 in Q2 had no external flows, so it doesn't test the Dietz weighting. Swap in a period with a deposit or withdrawal, such as ACC-3 or ACC-4 in Q3.

Your README hand-check

Realized gain on sale T0126 (ACC-1, US3) works without FX. The buys are 91, 111 and 174 units, costing 19,790.68 + 26,355.84 + 43,463.46 = 89,609.98 for 376 units, so average cost is 238.3244. Selling 127 units costs 30,267.20 against proceeds of 36,964.62, a gain of 6,697.42. That matches the tool's figure.

Next steps
Fix the Phase 0 items above, then add the seventh finding to assumptions.md.
Save the prompt and this output in ailogs/01-answer-key.md.
Commit with feat: independent answer key.
Then tell me, and I'll generate the Phase 2 PDF against these exact definitions.

## Note on changes after review

- Filled `spec/assumptions.md` with the six findings plus GB1 pence (7th finding) and T0127 cash-overstatement note.
- Filled `requirements.txt` with the Phase 0 dependency list (duckdb, fastapi, uvicorn, python-dotenv, pyyaml, groq).
- Made `python evals/answer_key.py` the documented primary command; kept Makefile targets (`key`, `check`) as convenience.
- Copied the existing `spec/00-brief.pdf` to `spec/briefspec.pdf`; `00-brief.pdf` contains the briefspec content, and no original "Take-home A" brief PDF was present in the repo to restore.
- Labeled 2026 bond fund dividend yields as year-to-date, not annualized; kept the documented denominator including zero-value pre-purchase month-ends.
- Swapped Q24 to ACC-4's Q3 2026 Modified Dietz return (USD), which includes the 2026-08-21 32,200 GBP deposit and therefore exercises Dietz weighting.
- Added T0127 cash-overstatement note and T0126 hand-check to README.
- Taste preference recorded via the taste tool (not hand-edited).
