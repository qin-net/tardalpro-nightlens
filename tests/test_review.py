import json
from pathlib import Path

import pytest

from nightlens.grade import GradeCandidate, grade
from nightlens.report import AlarmCard, ReportData, render_report, write_report
from nightlens.review import (
    InvalidVerdictError,
    Review,
    append_review,
    effective_vlm,
    regrade,
)


def _candidate(*, vlm: str = "not_run", q_pair: str = "ok") -> GradeCandidate:
    return GradeCandidate(
        id="A1",
        q_pair=q_pair,
        support=frozenset({"ir"}),
        n_independent=1,
        vlm=vlm,
        evidence_ids=("E1",),
    )


def _review(
    verdict: str,
    *,
    review_id: str = "r1",
    alarm_id: str = "A1",
    note: str = "",
    reviewer: str = "值班员",
    created_at: str = "2026-12-06T22:00:00",
) -> Review:
    return Review(
        id=review_id,
        alarm_id=alarm_id,
        verdict=verdict,
        note=note,
        reviewer=reviewer,
        created_at=created_at,
    )


def test_invalid_verdict_is_rejected_without_appending() -> None:
    reviews = append_review((), _review("confirm"))

    with pytest.raises(InvalidVerdictError):
        append_review(reviews, _review("maybe", review_id="r2"))

    assert len(reviews) == 1


def test_confirm_lifts_pending_to_mid() -> None:
    """人工确认 +1 档；单源最高只能到「中」，不越过检测证据。"""

    reviews = append_review((), _review("confirm"))

    result = regrade(_candidate(), reviews)

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R6"


def test_reject_downgrades_pending_to_normal() -> None:
    reviews = append_review((), _review("reject"))

    result = regrade(_candidate(), reviews)

    assert result is not None
    assert result.level == "normal"
    assert "vlm_denied" in result.reason_codes
    assert result.evidence_ids == ("E1",)


def test_note_does_not_change_level() -> None:
    reviews = append_review((), _review("note", note="画面里有反光"))

    result = regrade(_candidate(), reviews)

    assert result is not None
    assert result.level == "pending"


def test_last_review_wins_and_history_is_kept() -> None:
    reviews = append_review((), _review("confirm", review_id="r1"))
    reviews = append_review(reviews, _review("reject", review_id="r2"))

    assert [review.verdict for review in reviews] == ["confirm", "reject"]
    result = regrade(_candidate(), reviews)
    assert result is not None
    assert result.level == "normal"


def test_degraded_cap_still_applies_after_confirm() -> None:
    reviews = append_review((), _review("confirm"))

    result = regrade(_candidate(q_pair="degraded"), reviews)

    assert result is not None
    assert result.level == "pending"
    assert "quality_degraded" in result.reason_codes


def test_reviews_for_other_alarms_are_ignored() -> None:
    reviews = (_review("confirm", alarm_id="A2"),)

    assert effective_vlm("A1", "not_run", reviews) == "not_run"


def test_no_reviews_keeps_original_grade() -> None:
    result = regrade(_candidate(), ())

    assert result is not None
    assert result.level == grade(_candidate()).level  # type: ignore[union-attr]


def _alarm(alarm_id: str, level: str) -> AlarmCard:
    return AlarmCard(
        id=alarm_id,
        level=level,
        candidate_ids=(f"{alarm_id}-c",),
        evidence_ids=("E1",),
        reason_codes=("single_source_unfused",),
        rank=1,
    )


def test_v2_does_not_overwrite_v1(tmp_path: Path) -> None:
    v1 = render_report(ReportData(batch_id="B1", version=1, alarms=(_alarm("A1", "pending"),)))
    write_report(v1, tmp_path)
    v1_before = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))

    v2 = render_report(ReportData(batch_id="B1", version=2, alarms=(_alarm("A1", "normal"),)))
    json_path, md_path = write_report(v2, tmp_path, version=2)

    assert json_path == tmp_path / "report_v2.json"
    assert json_path.exists()
    assert md_path is not None and md_path.exists()
    assert json.loads(json_path.read_text(encoding="utf-8"))["version"] == 2
    v1_after = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert v1_after == v1_before
    assert v1_after["version"] == 1
    assert (tmp_path / "report.md").exists()
