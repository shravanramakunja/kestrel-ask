from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

import api.main as api_main


@pytest.fixture()
def client():
    with TestClient(api_main.app) as test_client:
        yield test_client


def _agent_result(**overrides):
    result = {
        "answer": "The total is 10 USD.",
        "sql": "SELECT 10 AS total",
        "rows": [{"total": 10}],
        "can_answer": True,
        "reason": None,
        "tokens_in": 12,
        "tokens_out": 8,
        "latency_s": 0.2,
        "retries": 0,
    }
    result.update(overrides)
    return result


def test_answered(client, monkeypatch):
    monkeypatch.delenv("PROMPT_VERSION", raising=False)
    monkeypatch.setattr(api_main, "ask", lambda q, prompt_version="v1": _agent_result())
    response = client.post("/ask", json={"question": "What is the total?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["answer"] == "The total is 10 USD."
    assert body["sql"] == "SELECT 10 AS total"
    assert body["columns"] == ["total"]
    assert body["rows"] == [{"total": 10}]
    assert body["can_answer"] is True
    assert body["reason"] is None
    assert body["prompt_version"] == "v2"
    assert body["latency_s"] == 0.2
    assert body["retries"] == 0
    assert body["tokens_in"] == 12
    assert body["tokens_out"] == 8


def test_trimmed_question_and_prompt_version(client, monkeypatch):
    calls = []
    monkeypatch.setenv("PROMPT_VERSION", "v2")

    def fake_ask(question, prompt_version="v1"):
        calls.append((question, prompt_version))
        return _agent_result()

    monkeypatch.setattr(api_main, "ask", fake_ask)
    response = client.post("/ask", json={"question": "  padded question  "})
    assert response.status_code == 200
    assert calls == [("padded question", "v2")]


def test_refused(client, monkeypatch):
    monkeypatch.setattr(
        api_main,
        "ask",
        lambda q, prompt_version="v1": _agent_result(
            answer="No 2025 data",
            sql=None,
            rows=[],
            can_answer=False,
            reason="No 2025 data",
        ),
    )
    response = client.post("/ask", json={"question": "2025 yield?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "refused"
    assert body["can_answer"] is False
    assert body["reason"] == "No 2025 data"
    assert body["sql"] is None
    assert body["columns"] == []
    assert body["rows"] == []


def test_no_data(client, monkeypatch):
    monkeypatch.setattr(
        api_main,
        "ask",
        lambda q, prompt_version="v1": _agent_result(
            answer="no data found",
            sql="SELECT * FROM empty_table",
            rows=[],
            can_answer=True,
        ),
    )
    response = client.post("/ask", json={"question": "Any rows?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "no_data"
    assert body["sql"] == "SELECT * FROM empty_table"
    assert body["rows"] == []


def test_error_is_generic(client, monkeypatch):
    def fail_ask(question, prompt_version="v1"):
        raise RuntimeError("SECRET_TRACEBACK path=/secret/file")

    monkeypatch.setattr(api_main, "ask", fail_ask)
    response = client.post("/ask", json={"question": "Break it"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["answer"] == "Something went wrong. Try again."
    assert "SECRET_TRACEBACK" not in response.text
    assert "Traceback" not in response.text
    assert "secret/file" not in response.text
    assert body["sql"] is None
    assert body["columns"] == []
    assert body["rows"] == []


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_invalid_question_rejected(client, question):
    response = client.post("/ask", json={"question": question})
    assert response.status_code == 422


def test_missing_question_rejected(client):
    response = client.post("/ask", json={})
    assert response.status_code == 422


def test_decimal_and_date_serialised(client, monkeypatch):
    rows = [
        {
            "amount": Decimal("12.34"),
            "day": date(2026, 1, 2),
            "when": datetime(2026, 1, 2, 3, 4, 5),
            "nan": float("nan"),
            "inf": float("inf"),
            "neg_inf": float("-inf"),
        }
    ]
    monkeypatch.setattr(
        api_main,
        "ask",
        lambda q, prompt_version="v1": _agent_result(
            answer="Serialized.", rows=rows, sql="SELECT 1"
        ),
    )
    response = client.post("/ask", json={"question": "Serialize values"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    row = body["rows"][0]
    assert row["amount"] == "12.34"
    assert row["day"] == "2026-01-02"
    assert row["when"] == "2026-01-02T03:04:05"
    assert row["nan"] is None
    assert row["inf"] is None
    assert row["neg_inf"] is None


def test_health(client, monkeypatch):
    monkeypatch.setenv("MODEL", "test-model-id")
    monkeypatch.setenv("PROMPT_VERSION", "v2")
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["model"] == "test-model-id"
    assert body["prompt_version"] == "v2"


def test_health_reports_db_failure(client, monkeypatch):
    monkeypatch.setitem(api_main._STATE, "db_error", "database build failed")
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["db_error"] == "database build failed"
