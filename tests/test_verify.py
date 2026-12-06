import numpy as np
import pytest

from nightlens.crop import CropResult
from nightlens.verify import (
    ALLOWED_QUESTIONS,
    VERIFY_QUESTION,
    InvalidQuestionError,
    VerifyItem,
    parse_response,
    verify,
)


def _crop(evidence_id: str = "E1") -> CropResult:
    return CropResult(
        evidence_id=evidence_id,
        crop_sha256="0" * 64,
        image=np.zeros((8, 8, 3), dtype=np.uint8),
        box=(0, 0, 8, 8),
        source="ir",
    )


def _item(candidate_id: str = "C1", evidence_id: str = "E1") -> VerifyItem:
    return VerifyItem(candidate_id=candidate_id, crop=_crop(evidence_id))


def test_question_is_fixed_and_mentions_unclear() -> None:
    assert VERIFY_QUESTION in ALLOWED_QUESTIONS
    assert "看不清" in VERIFY_QUESTION
    assert "是否为" not in VERIFY_QUESTION


def test_leading_question_is_rejected_before_any_call() -> None:
    calls: list[str] = []

    def client(image: np.ndarray, question: str) -> str:
        calls.append(question)
        return "person"

    with pytest.raises(InvalidQuestionError):
        verify([_item()], client, question="是否为行人？")

    assert calls == []


def test_json_label_is_parsed() -> None:
    observation = parse_response('{"label": "车", "confidence": "high", "desc": "卡车"}')

    assert observation.label == "vehicle"
    assert observation.confidence == "high"
    assert observation.desc == "卡车"


def test_fenced_json_is_parsed() -> None:
    observation = parse_response('```json\n{"label": "人", "confidence": "medium"}\n```')

    assert observation.label == "person"
    assert observation.confidence == "medium"


def test_prose_label_is_parsed() -> None:
    observation = parse_response("站立人形，位于围栏边")

    assert observation.label == "person"
    assert observation.desc == "站立人形，位于围栏边"


def test_ambiguous_or_unknown_text_falls_back_to_unclear() -> None:
    assert parse_response("看不清，可能是人").label == "unclear"
    assert parse_response("banana").label == "unclear"
    assert parse_response("").label == "unclear"


def test_verify_attaches_crop_evidence_and_tool_version() -> None:
    def client(image: np.ndarray, question: str) -> str:
        return "person"

    result = verify([_item(evidence_id="E42")], client, tool_ver="qwen2.5-vl@abc")

    assert result[0].evidence_id == "E42"
    assert result[0].tool_ver == "qwen2.5-vl@abc"
    assert result[0].label == "person"


def test_timeout_marks_unknown_and_continues() -> None:
    calls: list[str] = []

    def client(image: np.ndarray, question: str) -> str:
        calls.append(question)
        if len(calls) == 1:
            raise TimeoutError("10s")
        return "person"

    results = verify([_item("C1", "E1"), _item("C2", "E2")], client)

    assert [result.label for result in results] == ["unknown", "person"]
    assert results[1].evidence_id == "E2"


def test_budget_marks_31st_candidate_skipped() -> None:
    calls: list[str] = []

    def client(image: np.ndarray, question: str) -> str:
        calls.append(question)
        return "person"

    items = [_item(f"C{i}", f"E{i}") for i in range(31)]
    results = verify(items, client, limit=30)

    assert len(calls) == 30
    assert results[30].label == "skipped_budget"
    assert results[30].evidence_id == "E30"


def test_two_crops_of_same_candidate_count_once_against_budget() -> None:
    calls: list[str] = []

    def client(image: np.ndarray, question: str) -> str:
        calls.append(question)
        return "person"

    items = [_item("C1", "E1"), _item("C1", "E2"), _item("C2", "E3")]
    results = verify(items, client, limit=2)

    assert len(calls) == 3
    assert [result.label for result in results] == ["person", "person", "person"]


def test_question_passed_to_client_is_the_constant() -> None:
    seen: list[str] = []

    def client(image: np.ndarray, question: str) -> str:
        seen.append(question)
        return "unclear"

    verify([_item()], client)

    assert seen == [VERIFY_QUESTION]
