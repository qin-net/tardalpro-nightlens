import numpy as np

from nightlens.crop import CropResult
from nightlens.grade import GradeCandidate, grade
from nightlens.vlm import run_vlm_stage


def _candidate(candidate_id: str, *, vlm: str = "not_run", support: str = "ir") -> GradeCandidate:
    return GradeCandidate(
        id=candidate_id,
        support=frozenset({support}),
        n_independent=1,
        vlm=vlm,
        evidence_ids=(f"{candidate_id}-E0",),
    )


def _crop(candidate_id: str) -> CropResult:
    return CropResult(
        evidence_id=f"{candidate_id}-E1",
        crop_sha256="0" * 64,
        image=np.zeros((8, 8, 3), dtype=np.uint8),
        box=(0, 0, 8, 8),
        source="ir",
    )


def _never_called(image: np.ndarray, question: str) -> str:
    raise AssertionError("VLM must not be called with --no-vlm")


def test_no_vlm_forces_not_run_even_for_stale_values() -> None:
    candidates = (_candidate("C1", vlm="confirm"),)

    result = run_vlm_stage(candidates, {}, _never_called, enabled=False)

    assert result[0].vlm == "not_run"
    assert result[0].id == "C1"
    assert result[0].evidence_ids == ("C1-E0",)


def test_no_vlm_keeps_rule_grading_without_error() -> None:
    single = run_vlm_stage((_candidate("C1"),), {}, _never_called, enabled=False)
    double = run_vlm_stage(
        (_candidate("C2", support="vi"),), {}, _never_called, enabled=False
    )

    assert grade(single[0]).level == "pending"  # type: ignore[union-attr]
    assert grade(double[0]).level == "pending"  # type: ignore[union-attr]


def test_no_vlm_with_double_source_goes_to_r3() -> None:
    candidate = GradeCandidate(
        id="C1",
        support=frozenset({"vi", "ir"}),
        n_independent=2,
        evidence_ids=(),
    )

    result = run_vlm_stage((candidate,), {}, _never_called, enabled=False)

    graded = grade(result[0])
    assert graded is not None
    assert graded.rule == "R3"
    assert graded.level == "mid"


def test_enabled_stage_applies_results() -> None:
    candidates = (_candidate("C1"), _candidate("C2"))
    crops = {"C1": [_crop("C1")], "C2": [_crop("C2")]}

    def client(image: np.ndarray, question: str) -> str:
        return "person"

    result = run_vlm_stage(candidates, crops, client)

    assert [candidate.vlm for candidate in result] == ["confirm", "confirm"]
    assert result[0].evidence_ids == ("C1-E0", "C1-E1")


def test_enabled_stage_without_crops_keeps_not_run() -> None:
    result = run_vlm_stage((_candidate("C1"),), {}, _never_called)

    assert result[0].vlm == "not_run"


def test_budget_is_shared_across_the_whole_batch() -> None:
    calls: list[str] = []

    def client(image: np.ndarray, question: str) -> str:
        calls.append(question)
        return "person"

    candidates = tuple(_candidate(f"C{i}") for i in range(31))
    crops = {f"C{i}": [_crop(f"C{i}")] for i in range(31)}

    result = run_vlm_stage(candidates, crops, client, limit=30)

    assert len(calls) == 30
    assert result[30].vlm == "unknown"
    assert result[29].vlm == "confirm"
