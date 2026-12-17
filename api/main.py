import logging
import math
import os
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal

from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel, field_validator

from agent.agent import ask
from agent.db import DB_PATH, build_db

load_dotenv()

logger = logging.getLogger("kestrel.api")
_STATE = {"db_error": None}


class AskRequest(BaseModel):
    question: str

    @field_validator("question")
    @classmethod
    def clean_question(cls, value):
        text = value.strip()
        if not (1 <= len(text) <= 500):
            raise ValueError("question must be 1 to 500 characters after trimming")
        return text


def _prompt_version():
    return os.environ.get("PROMPT_VERSION") or "v2"


def _ensure_db():
    if DB_PATH.exists():
        return
    try:
        build_db()
        _STATE["db_error"] = None
    except Exception:
        logger.exception("Failed to build portfolio.duckdb at startup")
        _STATE["db_error"] = "database build failed"


@asynccontextmanager
async def lifespan(app):
    _ensure_db()
    yield


# Local demo only: no auth. Run bound to 127.0.0.1 with uvicorn.
app = FastAPI(title="Kestrel Ask My Portfolio API", lifespan=lifespan)


def _json_safe(value):
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Decimal):
        return str(value) if value.is_finite() else None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return str(value)


def _columns_for(result, rows):
    if rows and isinstance(rows[0], dict):
        columns = []
        for row in rows:
            if isinstance(row, dict):
                for key in row:
                    if key not in columns:
                        columns.append(key)
        return columns
    columns = result.get("columns")
    if columns:
        return list(columns)
    return []


def _build_response(
    status,
    answer,
    sql,
    columns,
    rows,
    can_answer,
    reason,
    prompt_version,
    latency_s,
    retries,
    tokens_in,
    tokens_out,
):
    return {
        "status": status,
        "answer": _json_safe(answer),
        "sql": _json_safe(sql),
        "columns": _json_safe(columns),
        "rows": _json_safe(rows),
        "can_answer": _json_safe(can_answer),
        "reason": _json_safe(reason),
        "prompt_version": prompt_version,
        "latency_s": _json_safe(latency_s),
        "retries": _json_safe(retries),
        "tokens_in": _json_safe(tokens_in),
        "tokens_out": _json_safe(tokens_out),
    }


@app.get("/health")
def health():
    body = {
        "ok": _STATE["db_error"] is None,
        "model": os.environ.get("MODEL"),
        "prompt_version": _prompt_version(),
    }
    if _STATE["db_error"] is not None:
        body["db_error"] = _STATE["db_error"]
    return body


@app.post("/ask")
def ask_question(payload: AskRequest):
    prompt_version = _prompt_version()
    started = time.perf_counter()
    try:
        result = ask(payload.question, prompt_version=prompt_version)
    except Exception:
        logger.exception("ask() failed")
        elapsed = round(time.perf_counter() - started, 3)
        return _build_response(
            "error",
            "Something went wrong. Try again.",
            None,
            [],
            [],
            None,
            None,
            prompt_version,
            elapsed,
            0,
            0,
            0,
        )

    result = result or {}
    rows = result.get("rows") or []
    columns = _columns_for(result, rows)
    answer = result.get("answer")
    can_answer = result.get("can_answer")

    if can_answer is False:
        status = "refused"
        columns = []
        rows = []
    elif str(answer or "").strip().lower() == "no data found" or not rows:
        status = "no_data"
    else:
        status = "answered"

    latency_s = result.get("latency_s")
    if latency_s is None:
        latency_s = round(time.perf_counter() - started, 3)

    return _build_response(
        status,
        answer,
        result.get("sql"),
        columns,
        rows,
        can_answer,
        result.get("reason"),
        prompt_version,
        latency_s,
        result.get("retries", 0),
        result.get("tokens_in", 0),
        result.get("tokens_out", 0),
    )
