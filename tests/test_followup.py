import pytest

from nightlens.followup import AnswerRef, answer


def _alarm(**overrides):
    base = {
        "id": "AL-c1",
        "batch_id": "B1",
        "level": "high",
        "rank": 1,
        "reason_codes": ["double_source_matched"],
        "evidence_ids": ["E1", "E2"],
    }
    base.update(overrides)
    return base


def _candidate():
    return {
        "derived": {"fused": False},
        "support": {
            "vi": {"box": [0.0, 0.0, 10.0, 10.0]},
            "ir": {"box": [0.0, 0.0, 10.0, 10.0]},
        },
    }


def _index():
    return {
        "E1": {"exists": True, "kind": "vi"},
        "E2": {"exists": True, "kind": "ir"},
    }


def _report(**overrides):
    base = {
        "batch_id": "B1",
        "queue": [
            {"id": "AL-c1", "level": "high", "rank": 1},
            {"id": "AL-c2", "level": "high", "rank": 2},
            {"id": "AL-c3", "level": "mid", "rank": 3},
            {"id": "AL-c4", "level": "mid", "rank": 4},
        ],
        "review_budget": 20,
        "deferred_count": 30,
        "over_budget": False,
        "suggestion": None,
    }
    base.update(overrides)
    return base


def test_grade_reason_cites_rule_iou_and_evidence():
    result = answer("grade_reason", _alarm(), _report(), _candidate(), _index())

    assert result.refused is False
    assert "高" in result.answer
    assert "R2" in result.answer
    assert "IoU 1.00" in result.answer
    assert "E1" in result.answer and "E2" in result.answer
    assert AnswerRef("rule", "R2") in result.refs
    assert AnswerRef("evidence", "E1") in result.refs


def test_evidence_location_cites_url_and_box():
    result = answer("evidence_location", _alarm(), _report(), _candidate(), _index())

    assert result.refused is False
    assert "/api/v1/batches/B1/evidence/E1" in result.answer
    assert "/api/v1/batches/B1/evidence/E2" in result.answer
    assert "框 0,0,10,10" in result.answer
    assert AnswerRef("evidence", "E2") in result.refs


def test_priority_cites_rank_budget_and_deferred():
    result = answer("priority", _alarm(), _report(), _candidate(), _index())

    assert result.refused is False
    assert "AL-c1" in result.answer
    assert "AL-c3" in result.answer
    assert "AL-c4" not in result.answer
    assert "预算 20 条" in result.answer
    assert "推迟 30 条" in result.answer
    assert AnswerRef("report", "deferred_count") in result.refs


def test_unknown_question_is_rejected():
    with pytest.raises(ValueError, match="question"):
        answer("free_chat", _alarm(), _report(), _candidate(), _index())


def test_missing_reason_codes_refuses():
    result = answer(
        "grade_reason", _alarm(reason_codes=[]), _report(), _candidate(), _index()
    )

    assert result.refused is True
    assert "reason_codes" in result.missing
    assert "证据不足" in result.answer


def test_unknown_reason_code_refuses():
    result = answer(
        "grade_reason",
        _alarm(reason_codes=["made_up"]),
        _report(),
        _candidate(),
        _index(),
    )

    assert result.refused is True
    assert "reason_codes:made_up" in result.missing


def test_missing_evidence_file_refuses_evidence_question():
    index = _index()
    index["E2"] = {"exists": False, "kind": "ir"}

    result = answer(
        "evidence_location", _alarm(), _report(), _candidate(), index
    )

    assert result.refused is True
    assert "evidence:E2" in result.missing


def test_derived_only_evidence_refuses_evidence_question():
    index = {"E1": {"exists": True, "kind": "derived"}}

    result = answer(
        "evidence_location",
        _alarm(evidence_ids=["E1"]),
        _report(),
        _candidate(),
        index,
    )

    assert result.refused is True
    assert "independent_evidence:E1" in result.missing


def test_missing_budget_fields_refuses_priority_question():
    report = _report()
    del report["deferred_count"]

    result = answer("priority", _alarm(), report, _candidate(), _index())

    assert result.refused is True
    assert "deferred_count" in result.missing


def test_answers_are_deterministic():
    first = answer("grade_reason", _alarm(), _report(), _candidate(), _index())
    second = answer("grade_reason", _alarm(), _report(), _candidate(), _index())

    assert first == second
