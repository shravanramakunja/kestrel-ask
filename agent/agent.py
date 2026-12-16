import json
import re
import sys
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb

from agent.db import DB_PATH
from agent.llm import complete

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
ROW_CAP = 200

FORBIDDEN_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "ATTACH",
    "COPY",
    "PRAGMA",
    "INSTALL",
    "LOAD",
    "EXPORT",
}
BLOCKED_FUNCTIONS = (
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "read_json",
    "read_json_auto",
    "read_text",
    "read_blob",
    "parquet_scan",
    "glob",
)

SUMMARY_SYSTEM = (
    "You answer questions about investment data in ONE sentence. "
    "Use only numbers that appear in the provided rows, copied exactly. "
    "Do not do new arithmetic, rounding, or currency conversion. "
    "If a relevant excluded item is shown, mention it."
)


def validate_sql(sql):
    """Accept one read-only SELECT/WITH statement; reject unsafe SQL."""
    if not isinstance(sql, str):
        raise ValueError("SQL must be a string")
    cleaned = sql.strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].rstrip()
    if not cleaned:
        raise ValueError("Empty SQL")
    if ";" in cleaned:
        raise ValueError("Only one SQL statement is allowed")
    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        raise ValueError("SQL must start with SELECT or WITH")

    upper = cleaned.upper()
    for keyword in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{keyword}\b", upper):
            raise ValueError(f"Forbidden SQL keyword: {keyword}")

    lower = cleaned.lower()
    for func in BLOCKED_FUNCTIONS:
        if re.search(rf"\b{re.escape(func)}\s*\(", lower):
            raise ValueError(f"Forbidden file-reading function: {func}")
    return cleaned


def _parse_json(text):
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def _collect_call(system, user, json_mode):
    result = complete(system, user, json_mode=json_mode)
    return result


def _format_cell(name, value, row):
    if value is None:
        return "NULL"
    lname = name.lower()
    if isinstance(value, float):
        if any(hint in lname for hint in ("return", "yield", "fraction", "share")):
            return f"{value * 100:.2f}%"
        if lname.endswith("_usd"):
            return f"{value:,.2f} USD"
        if lname.endswith("_local") or any(
            hint in lname
            for hint in (
                "amount",
                "proceeds",
                "gain",
                "cost",
                "value",
                "flow",
                "fee",
                "dividend",
            )
        ):
            currency = row.get("currency")
            return f"{value:,.2f} {currency}" if currency else f"{value:,.2f}"
        return f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def _format_rows(column_names, rows):
    lines = [" | ".join(column_names)]
    for row in rows:
        row_map = dict(zip(column_names, row))
        lines.append(
            " | ".join(
                _format_cell(name, value, row_map)
                for name, value in zip(column_names, row)
            )
        )
    return "\n".join(lines)


def _jsonable_rows(column_names, rows):
    output = []
    for row in rows:
        item = {}
        for name, value in zip(column_names, row):
            if isinstance(value, (date, datetime)):
                value = value.isoformat()
            elif isinstance(value, Decimal):
                value = float(value)
            item[name] = value
        output.append(item)
    return output


def _execute(con, sql):
    cursor = con.execute(sql)
    column_names = [description[0] for description in cursor.description]
    rows = cursor.fetchmany(ROW_CAP)
    return column_names, rows


def _excluded_items_text(con):
    rows = con.execute(
        "SELECT txn_id, date, amount, currency, reason FROM excluded_items ORDER BY txn_id"
    ).fetchall()
    if not rows:
        return "None."
    return "\n".join(
        f"- {txn_id}: {amount} {currency}; {reason}"
        for txn_id, _date, amount, currency, reason in rows
    )


def ask(question, prompt_version="v1"):
    started = time.perf_counter()
    prompt_path = PROMPTS_DIR / f"{prompt_version}.txt"
    system_prompt = prompt_path.read_text(encoding="utf-8")

    tokens_in = 0
    tokens_out = 0
    retries = 0

    def record_call(system, user, json_mode):
        nonlocal tokens_in, tokens_out
        response = _collect_call(system, user, json_mode)
        tokens_in += response["tokens_in"]
        tokens_out += response["tokens_out"]
        return response["text"]

    # Call 1: question -> SQL JSON, with one retry on invalid JSON.
    text = record_call(system_prompt, question, True)
    try:
        payload = _parse_json(text)
    except (json.JSONDecodeError, ValueError):
        retries += 1
        text = record_call(
            system_prompt,
            f"{question}\n\nYour previous response was not valid JSON. Return valid JSON only.",
            True,
        )
        try:
            payload = _parse_json(text)
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"Model returned invalid JSON after retry: {exc}") from exc

    if not payload.get("can_answer", False):
        reason = payload.get("reason") or "The data cannot answer this question."
        return {
            "answer": reason,
            "sql": None,
            "rows": [],
            "can_answer": False,
            "reason": reason,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_s": round(time.perf_counter() - started, 3),
            "retries": retries,
        }

    raw_sql = payload.get("sql")
    try:
        sql = validate_sql(raw_sql)
    except ValueError as exc:
        return {
            "answer": f"Generated SQL was rejected by the safety guard: {exc}",
            "sql": raw_sql,
            "rows": [],
            "can_answer": False,
            "reason": f"SQL guard: {exc}",
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_s": round(time.perf_counter() - started, 3),
            "retries": retries,
        }

    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"{DB_PATH} is missing; run 'python -m agent.db' first"
        )

    con = duckdb.connect(
        str(DB_PATH),
        read_only=True,
        config={"enable_external_access": False},
    )
    try:
        try:
            column_names, raw_rows = _execute(con, sql)
        except Exception as exc:
            retries += 1
            error_text = str(exc)
            retry_user = (
                f"Question: {question}\n\n"
                f"Previous SQL:\n{sql}\n\n"
                f"SQL error:\n{error_text}\n\n"
                "Return corrected JSON."
            )
            retry_text = record_call(system_prompt, retry_user, True)
            try:
                retry_payload = _parse_json(retry_text)
            except (json.JSONDecodeError, ValueError) as json_exc:
                raise ValueError(
                    f"Model returned invalid JSON after SQL-error retry: {json_exc}"
                ) from json_exc
            if not retry_payload.get("can_answer", False):
                reason = retry_payload.get("reason") or "The data cannot answer this question."
                return {
                    "answer": reason,
                    "sql": None,
                    "rows": [],
                    "can_answer": False,
                    "reason": reason,
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "latency_s": round(time.perf_counter() - started, 3),
                    "retries": retries,
                }
            raw_sql = retry_payload.get("sql")
            try:
                sql = validate_sql(raw_sql)
            except ValueError as guard_exc:
                return {
                    "answer": f"Generated SQL was rejected by the safety guard: {guard_exc}",
                    "sql": raw_sql,
                    "rows": [],
                    "can_answer": False,
                    "reason": f"SQL guard: {guard_exc}",
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "latency_s": round(time.perf_counter() - started, 3),
                    "retries": retries,
                }
            try:
                column_names, raw_rows = _execute(con, sql)
            except Exception as retry_exc:
                return {
                    "answer": f"SQL error after retry: {retry_exc}",
                    "sql": sql,
                    "rows": [],
                    "can_answer": False,
                    "reason": f"SQL error after retry: {retry_exc}",
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "latency_s": round(time.perf_counter() - started, 3),
                    "retries": retries,
                }

        if not raw_rows or (column_names and raw_rows[0][0] is None):
            return {
                "answer": "no data found",
                "sql": sql,
                "rows": [],
                "can_answer": True,
                "reason": None,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "latency_s": round(time.perf_counter() - started, 3),
                "retries": retries,
            }

        formatted_rows = _format_rows(column_names, raw_rows)
        excluded_text = _excluded_items_text(con)
        summary_user = (
            f"Question: {question}\n\n"
            f"Formatted rows:\n{formatted_rows}\n\n"
            f"Excluded items:\n{excluded_text}\n\n"
            "Answer the question in ONE sentence using only these rows."
        )
        summary_text = record_call(SUMMARY_SYSTEM, summary_user, False)
        answer = summary_text.strip()
        return {
            "answer": answer,
            "sql": sql,
            "rows": _jsonable_rows(column_names, raw_rows),
            "can_answer": True,
            "reason": None,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_s": round(time.perf_counter() - started, 3),
            "retries": retries,
        }
    finally:
        con.close()


def main():
    if len(sys.argv) < 2:
        raise SystemExit('Usage: python -m agent.agent "question"')
    question = " ".join(sys.argv[1:])
    result = ask(question)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
