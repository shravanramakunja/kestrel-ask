# 04 - Web app (Phase 4)

## Prompt I sent (Phase 4 instructions)

Read spec/assumptions.md, spec/04-phase4-web.pdf, ailogs/03-evals.md and agent/agent.py
(the ask() signature and its return dict) first. Part B also needs spec/DESIGN.md.

CONTEXT
Phase 4 of a take-home. The brief: "A small web app (React, plus a lightweight Python
API). The user types a question and sees the answer, the SQL or code that ran, and the
rows it used." A FastAPI /ask endpoint calls ask(); a React page shows three panels:
Answer, SQL that ran, Rows used. Part A builds and tests the API. Part B builds the
React page in the design system from spec/DESIGN.md. Do not start Part B until I say
"go part B".

GLOBAL RULES
- Never run 'taste push'. Never create, read or commit a real .env.
- Do not run git commit. I commit myself.
- Do not modify data/, evals/, agent/views.sql, agent/db.py, agent/llm.py, anything in
  agent/prompts/, or spec/DESIGN.md. Do not change how ask() behaves.
- The only allowed change to agent/agent.py is ADDING a "columns" key to the dict ask()
  returns, and only if rows come back without column names. Tell me first, keep it
  additive, then run python -m pytest -v to show nothing broke.
- No LLM calls in tests. Windows shell: no make required, plain commands.
- Keys stay server-side. Never send a key, a stack trace or a raw exception to the
  browser.
- Keep every file small and readable; I must edit it by hand live.

=== PART A: API ===
STEP 1 - inspect, do not assume. Read agent/agent.py and tell me exactly what ask()
returns: the keys, the type of rows (dicts, tuples or other), whether column names are
available, and how the 'no data found' case and the refusal case are represented. Do not
run the LLM. Report before coding.

STEP 2 - api/main.py:
- POST /ask, body {"question": str}, 1 to 500 characters after trimming, validated with
  pydantic. GET /health returns ok, the MODEL env value and the prompt version.
- Prompt version from env PROMPT_VERSION, default "v2". Never hard-code a model name.
- Use plain def, not async def, because ask() blocks.
- Response JSON: status, answer, sql, columns, rows, can_answer, reason, prompt_version,
  latency_s, retries, tokens_in, tokens_out.
- status is derived in the API, never in the agent: "refused" if can_answer is false;
  "no_data" if the agent answered no data found or returned no rows; "error" if ask()
  raised; otherwise "answered". On error return HTTP 200 with status "error" and a short
  generic message; log the detail on the server only.
- Make every value JSON-safe (Decimal, date, datetime, NaN and inf become null or text).
- If portfolio.duckdb is missing, build it once at startup with agent.db.build_db(); if
  that fails, /health reports it.
- Bind to 127.0.0.1. No auth: local demo only; say so in a comment.
- Add httpx to requirements.txt.

STEP 3 - tests/test_api.py with FastAPI TestClient and ask() monkeypatched, no LLM:
answered, refused, no_data, error (generic message, no exception text), empty and
over-length question rejected, Decimal and date serialised, health.
Run python -m pytest -v and show results. Run the server with:
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
and tell me how to try it at http://127.0.0.1:8000/docs.
Write ailogs/04-web.md (see LOGGING). >>> STOP and wait for "go part B".

=== PART B: REACT PAGE (only after I say "go part B") ===
Read spec/DESIGN.md first. It is the design system. Use its tokens and component specs.
Do not invent colours, fonts, radii or shadows. [Part B instructions were supplied in the
same Phase 4 prompt: Vite + React, tokens.css copied verbatim, DM Sans, three panels,
status badges, notices, SQL/table styling, loading/error behaviour, build and deviations
log. Not started in Part A.]

LOGGING (ailogs/04-web.md)
- Create at the end of Part A, append at the end of Part B.
- Record: the prompt I sent, a summary of your response, test and build output, the list
  of design deviations, and anything odd. Add an empty "## My notes" section per part.
  Do not write my notes and do not edit earlier entries. Redact any key.

ASSUMPTIONS (spec/assumptions.md)
- Do not rewrite it. Append a "Phase 4 findings" section: the ask() shape you found, the
  status rules, the design deviations, anything surprising. If nothing, say so.

WHEN DONE WITH EACH PART
Show: file changes, test results, open questions. Then wait.

## Part A response summary

Step 1: `agent.ask()` shape (from `agent/agent.py`):
- `ask(question, prompt_version="v1")` returns a dict with keys: `answer`, `sql`, `rows`, `can_answer`, `reason`, `tokens_in`, `tokens_out`, `latency_s`, `retries`. There is no `columns` key.
- `rows` is a list of dicts; column names are the dict keys (built by `_jsonable_rows(column_names, raw_rows)`), so no columns change to `agent/agent.py` was needed.
- No-data-found: returns `answer: "no data found"`, `can_answer: True`, `reason: None`, `rows: []`, and the SQL in `sql`.
- Refusal: returns `can_answer: False`, `answer` = reason, `reason` set, `sql: None`, `rows: []`.
- Error paths inside ask (invalid JSON, guard rejection, SQL error after retry) raise or return can_answer False with a reason; the API catches raised exceptions as status `error`.

Files changed:
- `api/main.py`: FastAPI app with `POST /ask` (Pydantic trimmed 1..500 validation), `GET /health`, status derivation (`refused` / `no_data` / `answered` / `error`), generic error response with server-side logging, JSON-safe conversion (Decimal/date/datetime to text, NaN/inf to null), startup `build_db()` if `portfolio.duckdb` is missing, prompt version from `PROMPT_VERSION` default `v2`, plain `def` endpoints, local-demo/no-auth comment.
- `tests/test_api.py`: TestClient tests with `ask` monkeypatched (no LLM): answered, refused, no_data, error generic, empty/whitespace/over-length rejected, trimmed question + prompt version, Decimal/date/NaN serialisation, health ok and health DB failure.
- `requirements.txt`: added `httpx`.
- `ailogs/04-web.md`: this log.
- `spec/assumptions.md`: appended Phase 4 findings.
- `agent/agent.py` was **not** modified; forbidden files were not modified; no key or `.env` content read/printed; no commit run.

Run command: `python -m pytest -v`

## Test output

```text
37 passed, 2 warnings in 2.41s
```

(API tests: 12 passed; scoring 9; validator 9; views 7.)

## Live server smoke check

Started with:
`python -m uvicorn api.main:app --host 127.0.0.1 --port 8000`

Verified with `httpx` and then stopped the server:
- `GET /health` -> 200 `{"ok": true, "model": "openai/gpt-oss-20b", "prompt_version": "v2"}`
- `GET /docs` -> 200
- `POST /ask` with `{"question": ""}` -> 422 (validation; no LLM call)

## Open questions / odd

- `spec/DESIGN.md` is currently **missing** from the repo, so Part B cannot start until that file is added.
- `PROMPT_VERSION` is not in `.env` yet; API defaults to `v2`.
- No LLM/network call was made in tests or during the server smoke check.

## My notes

---

# Part B - React page

## Prompt I sent (Part B)

"check now and build it"

## Part B response summary

- `spec/DESIGN (1).md` was present; copied it verbatim to `spec/DESIGN.md` (the path Part B requires), leaving the original file untouched.
- Created Vite + React + plain CSS app under `web/`:
  - `package.json`, `package-lock.json`, `index.html`, `vite.config.js`
  - `src/main.jsx`, `src/App.jsx`, `src/tokens.css`, `src/App.css`
- `src/tokens.css` is the exact `:root { ... }` block extracted from `spec/DESIGN.md` (verified identical).
- Installed `react`, `react-dom`, `@fontsource/dm-sans`, `vite`, `@vitejs/plugin-react`; imported DM Sans weights 400/500/600/700 in `main.jsx`; no CDN.
- Vite proxies `/ask` and `/health` to `http://127.0.0.1:8000`.
- Implemented sticky header with Kestrel wordmark and prompt-version pill from `/health` (hidden if health fails), hero copy, ask form with disabled/loading states, six example buttons, three panels (Answer, SQL that ran, Rows used), status badges for answered/refused/no_data/error, notices, meta pills, SQL block, rows table with NULL styling and row count, and empty-state placeholders.
- Updated `.gitignore` with `node_modules/` and `web/dist/`.
- Did **not** run the page in a browser or claim visual correctness; build only.

## Build output

```text
> kestrel-web@0.0.0 build
> vite build

vite v8.4.4 building client environment for production...
transforming...
✓ 21 modules transformed.
dist/index.html                                            0.39 kB │ gzip:  0.26 kB
dist/assets/dm-sans-latin-ext-400-normal-BtiwyxMk.woff2    7.36 kB
... (DM Sans woff/woff2 assets) ...
dist/assets/index-Dkz8bqxe.js                            224.85 kB │ gzip: 70.35 kB
✓ built in 163ms
```

## Design checks

- `web/src/tokens.css` identical to the `:root` block in `spec/DESIGN.md`: true.
- Raw hex values in `web/src/App.css`: none.
- `box-shadow` in App.css: only `var(--shadow-subtle)` on the primary button.
- `dangerouslySetInnerHTML` / `localStorage`: absent.
- Ember usage: only the Refused badge (`badge-ember`).
- No raw border-radius under 12px in App.css.

## Deviations from DESIGN.md

1. **Primary button border colour:** spec says `1.5px solid #2c2e34`, but DESIGN.md has no token for that value and the Phase 4 rules require no raw hex in App.css. Used `var(--color-slate)` (#27272a), the closest existing token; should be revisited if a token is added.
2. **SQL block monospace:** uses a system monospace stack (`--font-mono`) instead of the single-font rule, as explicitly allowed for the SQL block by the Phase 4 spec.
3. **Refused badge text:** uses `--color-obsidian` on `--color-ember` instead of DESIGN.md's white-on-Ember, per the Phase 4 accessibility requirement (contrast).

## Odd / open questions

- `spec/DESIGN (1).md` was copied to `spec/DESIGN.md`; both files now exist. Delete the `(1)` file if only one copy is wanted.
- `npm` had `omit=dev` / `NODE_ENV=production` in the environment, so I installed dependencies with `npm install --include=dev` to get Vite and the React plugin.
- Browser behavior and visual checks were not run; the user will verify.

## My notes

