"""Phase 3 eval harness: runs expected_answers.json through the agent and scores it.

Scoring rules fixed before the first run:
- Answerable numeric: pass if expected number appears in raw returned rows.
  Amounts: abs diff <= TOLERANCE_AMOUNT (0.01).
  Fractions (returns, shares, yields): abs diff <= TOLERANCE_FRACTION (0.0001).
  Rows are scored, not the one-line sentence.
- By-account answers: every expected (key, value) pair must be found in a row.
- Text answers: expected string must be in the first returned row.
- Unanswerable: pass ONLY if can_answer is false with a non-empty reason.
  can_answer true + "no data found" = FAIL, flagged partial.
  A returned number = FAIL, flagged confident_wrong.
- Any exception = FAIL, recorded with the error; the run continues.
- sentence_faithful (separate): every number in the answer, thousands separators
  removed, must appear in the formatted rows.
- views_used (separate): tables/views named in the SQL. A passing returns,
  realized_gain, or yield answer that skips modified_dietz, realized_gains, or
  dividend_yield respectively is flagged right_answer_wrong_path.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.agent import _format_rows, ask

EVALS_DIR = Path(__file__).resolve().parent
CONFIGS_PATH = EVALS_DIR / "configs.yaml"
EXPECTED_PATH = EVALS_DIR / "expected_answers.json"
RESULTS_DIR = EVALS_DIR / "results"
RESULTS_MD = EVALS_DIR / "results.md"

TOLERANCE_AMOUNT = 0.01
TOLERANCE_FRACTION = 0.0001
FRACTION_UNITS = {"ratio"}

KNOWN_VIEWS = [
    "prices_fixed",
    "ledger",
    "excluded_items",
    "daily_values",
    "modified_dietz",
    "dividend_yield",
    "realized_gains",
    "accounts",
    "securities",
    "transactions",
    "prices",
    "fx_rates",
]
NUMBER_TOKEN_RE = re.compile(r"(?<![\d.,])[-+]?\d[\d,]*(?:\.\d+)?")


def _tolerance(entry):
    return TOLERANCE_FRACTION if entry.get("unit") in FRACTION_UNITS else TOLERANCE_AMOUNT


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _to_number(value):
    if _is_number(value):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text):
            return float(text)
    return None


def _row_values(row):
    if isinstance(row, dict):
        return list(row.values())
    if isinstance(row, (list, tuple)):
        return list(row)
    return [row]


def _all_numbers_in_rows(rows):
    numbers = []
    for row in rows or []:
        for value in _row_values(row):
            number = _to_number(value)
            if number is not None:
                numbers.append(number)
    return numbers


def _row_has_text(row, expected_text):
    expected = str(expected_text)
    return any(
        isinstance(value, str) and (value == expected or expected in value)
        for value in _row_values(row)
    )


def _numeric_leaves(value):
    if _is_number(value):
        return [float(value)]
    if isinstance(value, dict):
        leaves = []
        for item in value.values():
            leaves.extend(_numeric_leaves(item))
        return leaves
    if isinstance(value, (list, tuple)):
        leaves = []
        for item in value:
            leaves.extend(_numeric_leaves(item))
        return leaves
    return []


def _numbers_in_text(text):
    numbers = set()
    if not text:
        return numbers
    for token in NUMBER_TOKEN_RE.findall(str(text)):
        numbers.add(token.replace(",", ""))
    return numbers


def extract_views(sql):
    if not isinstance(sql, str):
        return []
    lowered = sql.lower()
    return [
        view
        for view in KNOWN_VIEWS
        if re.search(rf"\b{re.escape(view)}\b", lowered)
    ]


def _format_result_rows(rows):
    if not rows:
        return ""
    if isinstance(rows[0], dict):
        columns = list(rows[0].keys())
        tuples = [tuple(row.get(column) for column in columns) for row in rows]
    else:
        columns = [f"column_{i}" for i in range(len(rows[0]))]
        tuples = [tuple(row) for row in rows]
    return _format_rows(columns, tuples)


def check_sentence_faithful(answer, rows):
    answer_numbers = _numbers_in_text(answer)
    if not answer_numbers:
        return True
    formatted_rows = _format_result_rows(rows)
    formatted_numbers = _numbers_in_text(formatted_rows)
    return answer_numbers.issubset(formatted_numbers)


def _has_number_in_answer(answer):
    numbers = _numbers_in_text(answer)
    return any(not re.fullmatch(r"\d{4}", token) for token in numbers)


def _required_view(entry):
    category = entry.get("category")
    if category == "returns":
        return "modified_dietz"
    if category == "realized_gain":
        return "realized_gains"
    if "yield" in entry.get("question", "").lower():
        return "dividend_yield"
    return None


def score_answer(entry, result):
    """Score one question. Returns passed, flags, sentence_faithful, views_used."""
    result = result or {}
    error = result.get("error")
    views_used = extract_views(result.get("sql"))
    answer = result.get("answer")
    rows = result.get("rows") or []
    sentence_faithful = False if error else check_sentence_faithful(answer, rows)

    if error:
        return {
            "passed": False,
            "flags": ["error"],
            "sentence_faithful": False,
            "views_used": views_used,
        }

    flags = []
    can_answer = result.get("can_answer")
    expected = entry.get("expected")

    if not entry.get("answerable", False):
        if can_answer is False:
            if result.get("reason"):
                passed = True
            else:
                passed = False
                flags.append("missing_reason")
        else:
            passed = False
            if _all_numbers_in_rows(rows) or _has_number_in_answer(answer):
                flags.append("confident_wrong")
            else:
                flags.append("partial")
    elif can_answer is False:
        passed = False
        flags.append("wrong_refusal")
    elif _is_number(expected):
        passed = any(
            abs(number - float(expected)) <= _tolerance(entry)
            for number in _all_numbers_in_rows(rows)
        )
    elif isinstance(expected, str):
        if rows:
            passed = _row_has_text(rows[0], expected)
        else:
            passed = False
    elif isinstance(expected, dict) and all(_is_number(v) for v in expected.values()):
        tol = _tolerance(entry)
        passed = True
        for key, expected_value in expected.items():
            found = False
            for row in rows:
                values = _row_values(row)
                has_key = any(
                    isinstance(v, str) and v == str(key) for v in values
                )
                if not has_key:
                    continue
                if any(
                    n is not None and abs(n - float(expected_value)) <= tol
                    for n in (_to_number(v) for v in values)
                ):
                    found = True
                    break
            if not found:
                passed = False
                break
    elif isinstance(expected, dict):
        leaves = _numeric_leaves(expected)
        tol = _tolerance(entry)
        numbers = _all_numbers_in_rows(rows)
        passed = all(
            any(abs(number - leaf) <= tol for number in numbers)
            for leaf in leaves
        )
    else:
        passed = False

    required = _required_view(entry)
    if passed and entry.get("answerable") and required and required not in views_used:
        flags.append("right_answer_wrong_path")

    return {
        "passed": passed,
        "flags": flags,
        "sentence_faithful": sentence_faithful,
        "views_used": views_used,
    }


def _price(value):
    if value is None:
        return None
    if isinstance(value, str) and value.strip().upper() in {"", "TODO", "TBD", "N/A"}:
        return None
    return float(value)


def compute_cost(tokens_in, tokens_out, price_in, price_out):
    if price_in is None or price_out is None:
        return None
    return tokens_in / 1_000_000 * price_in + tokens_out / 1_000_000 * price_out


def _get_model():
    load_dotenv()
    model = os.environ.get("MODEL")
    if not model:
        raise RuntimeError("MODEL must be set in .env")
    return model


def _git_commit():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except Exception:
        return "unknown"


def run_suite(run_cfg, questions, model, run_date, git_commit, limit=None):
    selected = questions[:limit] if limit else questions
    price_in = _price(run_cfg.get("price_in_per_m"))
    price_out = _price(run_cfg.get("price_out_per_m"))
    delay_s = float(run_cfg.get("delay_s") or 0)
    records = []

    for index, entry in enumerate(selected):
        try:
            result = ask(entry["question"], prompt_version=run_cfg["prompt_version"])
        except Exception as exc:
            result = {
                "answer": None,
                "sql": None,
                "rows": [],
                "can_answer": None,
                "reason": None,
                "tokens_in": 0,
                "tokens_out": 0,
                "latency_s": 0.0,
                "retries": 0,
                "error": f"{type(exc).__name__}: {exc}",
            }

        scored = score_answer(entry, result)
        tokens_in = result.get("tokens_in") or 0
        tokens_out = result.get("tokens_out") or 0
        cost_usd = compute_cost(tokens_in, tokens_out, price_in, price_out)
        records.append(
            {
                "id": entry["id"],
                "category": entry["category"],
                "passed": scored["passed"],
                "flags": scored["flags"],
                "can_answer": result.get("can_answer"),
                "sql": result.get("sql"),
                "rows": result.get("rows", []),
                "answer": result.get("answer"),
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "latency_s": result.get("latency_s", 0.0),
                "retries": result.get("retries", 0),
                "cost_usd": cost_usd,
                "error": result.get("error"),
                "sentence_faithful": scored["sentence_faithful"],
                "views_used": scored["views_used"],
            }
        )
        if delay_s > 0 and index < len(selected) - 1:
            time.sleep(delay_s)

    return {
        "run": run_cfg["name"],
        "prompt_version": run_cfg["prompt_version"],
        "model": model,
        "date": run_date,
        "git_commit": git_commit,
        "prices": {
            "price_in_per_m": price_in,
            "price_out_per_m": price_out,
        },
        "questions": records,
    }


def summarize_run(run_data):
    records = run_data["questions"]
    total = len(records)
    passed = sum(1 for r in records if r["passed"])
    categories = sorted({r["category"] for r in records})
    by_category = {}
    for category in categories:
        rows = [r for r in records if r["category"] == category]
        by_category[category] = {
            "passed": sum(1 for r in rows if r["passed"]),
            "total": len(rows),
        }
    latencies = sorted(float(r["latency_s"] or 0) for r in records)
    if latencies:
        p95 = latencies[max(0, math.ceil(0.95 * len(latencies)) - 1)]
        avg_latency = sum(latencies) / len(latencies)
    else:
        p95 = 0.0
        avg_latency = 0.0
    costs = [r["cost_usd"] for r in records if r["cost_usd"] is not None]
    avg_cost = sum(costs) / total if costs else None
    return {
        "run": run_data["run"],
        "prompt_version": run_data["prompt_version"],
        "model": run_data["model"],
        "total": total,
        "passed": passed,
        "accuracy": passed / total if total else 0.0,
        "by_category": by_category,
        "partial": sum(1 for r in records if "partial" in r["flags"]),
        "confident_wrong": sum(
            1 for r in records if "confident_wrong" in r["flags"]
        ),
        "wrong_path": sum(
            1 for r in records if "right_answer_wrong_path" in r["flags"]
        ),
        "avg_latency": avg_latency,
        "p95_latency": p95,
        "avg_cost": avg_cost,
        "avg_tokens_in": sum(r["tokens_in"] for r in records) / total if total else 0,
        "avg_tokens_out": sum(r["tokens_out"] for r in records) / total if total else 0,
        "sentence_faithful_pct": (
            sum(1 for r in records if r["sentence_faithful"]) / total * 100
            if total
            else 0
        ),
    }


def _format_by_category(by_category):
    return "; ".join(
        f"{name}: {v['passed']}/{v['total']} ({v['passed'] / v['total'] * 100:.0f}%)"
        for name, v in by_category.items()
    )


def write_results_md(run_names):
    latest = {}
    if RESULTS_DIR.exists():
        for name in run_names:
            files = sorted(RESULTS_DIR.glob(f"{name}_*.json"))
            if files:
                latest[name] = json.loads(files[-1].read_text(encoding="utf-8"))
    lines = [
        "# Eval results",
        "",
        "| run | prompt | model | accuracy overall | accuracy by category | partial | confident_wrong | avg latency (s) | p95 latency (s) | avg cost per question (paid-tier est.) | avg tokens in/out | sentence_faithful % | wrong-path count |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name in run_names:
        if name not in latest:
            continue
        run_data = latest[name]
        summary = summarize_run(run_data)
        cost_text = (
            "n/a" if summary["avg_cost"] is None else f"${summary['avg_cost']:.6f}"
        )
        lines.append(
            "| {run} | {prompt} | {model} | {passed}/{total} ({acc:.1f}%) | {cat} | {partial} | {cw} | {lat:.3f} | {p95:.3f} | {cost} | {tin:.1f}/{tout:.1f} | {sf:.1f}% | {wp} |".format(
                run=summary["run"],
                prompt=summary["prompt_version"],
                model=summary["model"],
                passed=summary["passed"],
                total=summary["total"],
                acc=summary["accuracy"] * 100,
                cat=_format_by_category(summary["by_category"]),
                partial=summary["partial"],
                cw=summary["confident_wrong"],
                lat=summary["avg_latency"],
                p95=summary["p95_latency"],
                cost=cost_text,
                tin=summary["avg_tokens_in"],
                tout=summary["avg_tokens_out"],
                sf=summary["sentence_faithful_pct"],
                wp=summary["wrong_path"],
            )
        )
    lines.append("")
    lines.append(
        "Cost is a paid-tier estimate from configs.yaml prices; blank prices show n/a."
    )
    RESULTS_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", choices=["v1", "v2", "all"], default="all")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    configs = yaml.safe_load(CONFIGS_PATH.read_text(encoding="utf-8"))
    all_runs = configs["runs"]
    selected = [
        run
        for run in all_runs
        if args.run == "all" or run["name"] == args.run
    ]
    questions = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
    model = _get_model()
    primary_key = os.environ.get("GROQ_API_KEY")
    v2_key = os.environ.get("GROQ_API_KEY_V2")
    commit = _git_commit()
    run_date = date.today().isoformat()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    for run_cfg in selected:
        if run_cfg["name"] == "v2" and v2_key:
            os.environ["GROQ_API_KEY"] = v2_key
        elif primary_key:
            os.environ["GROQ_API_KEY"] = primary_key
        print(f"Running {run_cfg['name']} ({run_cfg['prompt_version']}) on {model} ...", flush=True)
        data = run_suite(
            run_cfg, questions, model, run_date, commit, limit=args.limit
        )
        out_path = RESULTS_DIR / f"{run_cfg['name']}_{run_date}.json"
        out_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        print(f"  wrote {out_path}", flush=True)

    write_results_md([run["name"] for run in all_runs])
    print(RESULTS_MD.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
