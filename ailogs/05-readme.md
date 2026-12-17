# 05 - README and cleanup (Phase 5)

## Prompt I sent (Phase 5 instructions)

Read spec/assumptions.md, spec/05-phase5-readme.pdf, README.md, Makefile,
requirements.txt, web/package.json, .env.example, .gitignore and every file in ailogs/ first.

CONTEXT
Phase 5 of a take-home: README and cleanup. I write the README analysis MYSELF, because I
will be asked about it live. Your job is an audit and an empty skeleton only.

GLOBAL RULES
- Never run 'taste push'. Never create, read or commit a real .env.
- Do not run git commit. I commit myself.
- This is a REPORT-ONLY audit. Do not edit, move or delete anything in agent/, api/, web/,
  evals/, tests/, data/ or ailogs/. The only files you may change are README.md (skeleton,
  step 2) and ailogs/05-readme.md (step 3).
- Windows PowerShell: give every command in PowerShell form. No make.
- Do not invent numbers, results or claims anywhere.

STEP 1 - AUDIT (report only, show me the output of each check)
a) Secrets: search tracked files and ailogs/ for gsk_, sk-, api_key=, GROQ_API_KEY= with
   a value, and any long random-looking token. List file and line number. MASK any value.
b) Tracked files that should not be: run git ls-files and flag .env, *.duckdb,
   node_modules, web/dist, __pycache__, .venv, .commandcode/settings.local.json,
   understanding/, and duplicates such as 'DESIGN (1).md'.
c) Dead code: in agent/, api/, evals/ and tests/ list unused imports, functions never
   called, commented-out blocks, TODO or FIXME, stray debug prints. List only.
d) ailogs: list which of 00-setup.md to 05-readme.md exist, and which have an empty
   "My notes" section. Do not fill them.
e) Setup: from the files above, write the exact PowerShell commands to (1) set up from a
   clean clone, (2) run the API and the web page, (3) run the evals, (4) run the tests.
   Count the setup commands. List anything a clean clone would be missing: dependencies
   not in requirements.txt or package.json, whether portfolio.duckdb is built
   automatically or needs a command, env variables used in code but absent from
   .env.example.
f) Size: list every file over 150 lines with its line count (candidates to simplify so I
   can explain them live).

STEP 2 - README SKELETON. Replace README.md with headings and bracketed placeholder
lines only, using the structure in section 4 of the spec PDF. Include the AI disclosure line
"Built with Command Code and Claude. Full logs are in /ailogs." and the setup commands
you found in step 1e. No analysis, no numbers, no results, no claims. Each placeholder is
one line telling me what to write.

STEP 3 - ailogs/05-readme.md: record this prompt, a summary of your response, and the
audit output. Add an empty "## My notes" section. Do not write my notes.

Then show: the audit results grouped as must-fix, should-fix and fine, and open questions.
STOP and wait. and remove the command code for the github it should not be visible in the github.

## Summary

- Ran the report-only audit with PowerShell and Python AST inspection.
- Replaced `README.md` with the empty skeleton from section 4 of the Phase 5 spec (placeholders only, setup commands, AI disclosure line).
- Created this audit log with an empty `## My notes`.
- Removed `.commandcode` from the tracked Git index (`git rm -r --cached .commandcode`) and added `.commandcode/` to `.gitignore`; local `.commandcode/` files remain on disk. No commit run.
- Did not modify agent/, api/, web/, evals/, tests/, data/, or other ailogs/.

## Audit output

### a) Secrets scan (tracked files + ailogs; values masked)

Masked matches found:

- `.env.example:1 [GROQ_API_KEY=] GROQ*** (len 26)` - placeholder `your-key-here`, not a secret.
- `agent/llm.py:31 [api_key=] api_*** (len 40)` - code `api_key = os.environ.get("GROQ_API_KEY")`, not a value.
- `agent/llm.py:38 [api_key=] api_*** (len 16)` - code `api_key=api_key`, not a value.
- `ailogs/02-agent.md:100,203 [GROQ_API_KEY=]` - quoted `.env.example` placeholders, not secrets.
- `ailogs/02-agent.md:150,151,160,234,235`, `ailogs/03-evals.md:132`, `evals/answer_key.py` multiple, `tests/test_views.py:92,100` - long-token matches were pytest names, separator lines, or commit hash `3c43***`; no key tokens found.
- No `gsk_` matches in tracked files or ailogs.

### b) Tracked files that should not be tracked

- `git ls-files` before cleanup matched: `.commandcode/taste/taste.md` (entire `.commandcode/` should not be on GitHub). Fixed by `git rm -r --cached .commandcode` and `.gitignore` rule `.commandcode/`; deletion is staged locally, local files remain.
- No tracked `.env`, `*.duckdb`, `node_modules`, `web/dist`, `__pycache__`, `.venv`, `understanding/`, or `DESIGN (1).md`.
- Working tree has untracked duplicate `spec/DESIGN (1).md` (path present; must delete or choose one copy before commit).
- Untracked `.commandcode/settings.json` and `.commandcode/taste/taste/taste.md` remain local and are now ignored; do not commit them.

### c) Dead code

- Unused imports in `agent/`, `api/`, `evals/`, `tests/`: none found.
- Function never called: `api/main.py:135 ask_question` is a FastAPI route handler (referenced by the decorator; false positive).
- TODO/FIXME comments: none. `evals/run_evals.py:279` contains the string literal `"TODO"` for blank price placeholders, not a comment.
- Commented-out code blocks: none found.
- Prints found: `agent/agent.py:354`, `agent/db.py:100`, `evals/answer_key.py` verification output, `evals/run_evals.py` progress/table output - all intended CLI output, not stray debug prints.
- No tests in `tests/test_api.py` call a real LLM.

### d) ailogs status

- `00-setup.md`: exists, empty file, no headings / no My notes.
- `01-answer-key.md`: exists, no `## My notes` heading.
- `02-agent.md`: exists, 2 `## My notes` sections: both EMPTY.
- `03-evals.md`: exists, 2 `## My notes` sections: first EMPTY, second FILLED (2 lines).
- `04-web.md`: exists, 2 `## My notes` sections: both EMPTY.
- `05-readme.md`: missing before this step; created now with empty `## My notes`.

### e) Setup commands (PowerShell)

Setup from a clean clone: 5 setup commands (clone, copy `.env`, pip install, build DuckDB, npm install). The `Set-Location` lines are navigation.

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

Run the API (terminal 1) and web page (terminal 2):

```powershell
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
Set-Location web
npm run dev
```

Run evals and tests:

```powershell
python evals/run_evals.py --run all
python -m pytest -v
```

Missing/should-fix from clean clone:
- `pydantic` is imported directly by `api/main.py` but is only present transitively via `fastapi`; not listed in `requirements.txt`.
- `portfolio.duckdb`: API startup builds it automatically via `_ensure_db`; `tests/test_views.py` builds it in its fixture; `agent.ask()` raises if missing; `evals/run_evals.py` does not build it. Therefore `python -m agent.db` must be in setup (5th setup command).
- Environment variables used in code but missing from `.env.example`: `PROMPT_VERSION` (API, defaults to `v2`) and `GROQ_API_KEY_V2` (optional second key for v2 run in `evals/run_evals.py`). `GROQ_API_KEY` and `MODEL` are present.
- `npm install` needed `--include=dev` in this environment because npm had `omit=dev` / `NODE_ENV=production`.

### f) Files over 150 lines

```text
1353 evals/answer_key.py
1031 evals/results/v2_2026-12-17.json
1028 evals/results/v1_2026-12-16.json
 937 web/package-lock.json
 515 evals/run_evals.py
 447 spec/DESIGN (1).md
 447 spec/DESIGN.md
 410 evals/expected_answers.json
 381 web/src/App.css
 358 agent/agent.py
 308 agent/views.sql
 294 ailogs/02-agent.md
 285 web/src/App.jsx
 243 ailogs/03-evals.md
 190 api/main.py
 185 tests/test_api.py
 184 ailogs/04-web.md
```

Data CSVs and generated PDFs were excluded from the line-count scan.

### Command-code cleanup

- `.gitignore`: `.commandcode/` added (replacing the narrower settings.local.json rule).
- `git rm -r --cached .commandcode`: staged deletion of `.commandcode/taste/taste.md`.
- Local `.commandcode/` contents remain on disk and are ignored; no commit run.

## Open questions

- Earlier pushed commits still contain `.commandcode/taste/taste.md` in Git history; untracking it now removes it from the next commit, not from history. Scrubbing history requires a rewrite and force-push decision (not done).
- Delete the untracked duplicate `spec/DESIGN (1).md` (keep only `spec/DESIGN.md`).
- Empty/missing `My notes` sections in `ailogs/00`-`04` need the user's own notes; `05-readme.md` notes section is empty.
- Clean-clone test must be run after committing all Phase 3-5 files and before final submission.
- `README.md` is an empty skeleton for the user to write; no analysis or numbers were added.

## Follow-up actions
- Deleted duplicate `spec/DESIGN (1).md`; `spec/DESIGN.md` remains.
- Rewrote Git history to purge `.commandcode/` from all commits (old commits had it in `b250c82`, `9501986`, `f0f71eb`, `3c43f02`). The old `9501986 first commit` became empty and was pruned. New main history: `0a11559` (answer key), `4764ecf` (views/tests), `14e016d` (agent).
- Force-pushed `origin/main` to `14e016d`; verified `git log origin/main -- .commandcode` returns 0 commits.
- Restored uncommitted Phase 3-5 work; `.commandcode/` remains local only and ignored via `.gitignore`. Local backup/stash/refs-original cleaned.

## My notes

