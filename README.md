# Kestrel "Ask My Portfolio"

Agent and independent answer key for answering questions about a multi-account, multi-currency investment portfolio. Base currency is USD. Full data assumptions are in `spec/assumptions.md`.

AI disclosure: Built with Command Code and Claude. Full logs are in `/ailogs`.

## Run the answer key (Phase 1)

Primary command (plain Python; works without `make`, including on Windows):

```bash
python evals/answer_key.py
```

Makefile convenience (where `make` is installed):

```bash
make key
```

This writes `evals/expected_answers.json` and prints the SQL-versus-Python verification table for the six required answers.

## Data quirks that affect answers

- **GB1 is quoted in pence.** Use `close / 100` as the GBP price everywhere; no other security has this issue.
- **T0127 is a 31.47 CHF fee in ACC-3 (EUR account) and `fx_rates.csv` has no CHF rate.** It is excluded from all USD totals and from ACC-3's local cash/return, and flagged separately. Because it is excluded from ACC-3's cash ledger, ACC-3's cash is overstated by that fee after 2026-10-19; required answers dated on or before 2026-09-30 are unaffected.
- **No 2025 data.** The 2025 bond fund dividend yield is unanswerable. The 2026 opening questions cover Jan-Nov 2026, year-to-date and not annualized.
- **Bond funds USBF and EUBF are reported separately.**
- **Market value includes each account's cash balance.** External flows for Modified Dietz are DEPOSIT and WITHDRAWAL only; dividends, interest and fees count as performance.

## Hand-check: realized gain on T0126 (ACC-1, US3)

Buys: `91 + 111 + 174 = 376` units costing `19,790.68 + 26,355.84 + 43,463.46 = 89,609.98` USD, so average cost is `89,609.98 / 376 = 238.3244`. Selling 127 units costs `127 x 238.3244 = 30,267.20` against proceeds of `36,964.62`, a realized gain of **6,697.42 USD**. No FX conversion (USD security/account), matching the answer key.
