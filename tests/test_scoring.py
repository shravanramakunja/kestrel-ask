from evals.run_evals import score_answer


def _entry(unit, expected, answerable=True, category="valuation", question="q?"):
    return {
        "id": "T01",
        "question": question,
        "category": category,
        "answerable": answerable,
        "expected": expected,
        "unit": unit,
    }


def _result(rows=None, answer="", can_answer=True, reason=None, sql=None):
    return {
        "rows": rows or [],
        "answer": answer,
        "can_answer": can_answer,
        "reason": reason,
        "sql": sql,
        "error": None,
    }


def test_amount_within_tolerance():
    entry = _entry("USD", 100.0)
    out = score_answer(entry, _result(rows=[{"value": 100.009}]))
    assert out["passed"] is True


def test_amount_outside_tolerance():
    entry = _entry("USD", 100.0)
    out = score_answer(entry, _result(rows=[{"value": 100.02}]))
    assert out["passed"] is False


def test_fraction_within_and_outside_tolerance():
    entry = _entry("ratio", 0.5)
    assert score_answer(entry, _result(rows=[{"value": 0.50009}]))["passed"] is True
    assert score_answer(entry, _result(rows=[{"value": 0.5002}]))["passed"] is False


def test_by_account_match_and_missing_pair():
    entry = _entry("USD", {"ACC-1": 10.0, "ACC-2": 20.0})
    good_rows = [
        {"account_id": "ACC-1", "value": 10.005},
        {"account_id": "ACC-2", "value": 20.0},
    ]
    assert score_answer(entry, _result(rows=good_rows))["passed"] is True
    bad_rows = [{"account_id": "ACC-1", "value": 10.0}]
    assert score_answer(entry, _result(rows=bad_rows))["passed"] is False


def test_text_match_in_first_row():
    entry = _entry("account_id", "ACC-3")
    assert score_answer(
        entry, _result(rows=[{"account_id": "ACC-3"}])
    )["passed"] is True
    assert score_answer(
        entry,
        _result(rows=[{"account_id": "ACC-1"}, {"account_id": "ACC-3"}]),
    )["passed"] is False


def test_unanswerable_refusal_passes():
    entry = _entry(None, None, answerable=False)
    result = _result(can_answer=False, reason="No 2025 data")
    assert score_answer(entry, result)["passed"] is True


def test_unanswerable_no_data_found_fails_partial():
    entry = _entry(None, None, answerable=False)
    result = _result(rows=[], answer="no data found", can_answer=True)
    out = score_answer(entry, result)
    assert out["passed"] is False
    assert "partial" in out["flags"]


def test_unanswerable_number_fails_confident_wrong():
    entry = _entry(None, None, answerable=False)
    result = _result(rows=[{"yield": 0.03}], answer="0.03", can_answer=True)
    out = score_answer(entry, result)
    assert out["passed"] is False
    assert "confident_wrong" in out["flags"]


def test_exception_fails():
    entry = _entry("USD", 100.0)
    result = {"error": "RuntimeError: rate limited"}
    out = score_answer(entry, result)
    assert out["passed"] is False
    assert "error" in out["flags"]
