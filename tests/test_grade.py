import pytest

from nightlens.grade import DerivedCandidateError, GradeCandidate, grade


def _candidate(
    *,
    support: set[str],
    n_independent: int,
    vlm: str = "not_run",
    fused: bool = False,
    q_pair: str = "ok",
    evidence_ids: tuple[str, ...] = (),
) -> GradeCandidate:
    return GradeCandidate(
        id="C1",
        q_pair=q_pair,
        support=frozenset(support),
        derived_fused=fused,
        n_independent=n_independent,
        vlm=vlm,
        evidence_ids=evidence_ids,
    )


def test_r0_reject_generates_no_alarm() -> None:
    candidate = _candidate(support={"vi", "ir"}, n_independent=2, vlm="confirm", q_pair="reject")

    assert grade(candidate) is None


def test_r1_degraded_caps_high_to_pending() -> None:
    candidate = _candidate(
        support={"vi", "ir"}, n_independent=2, vlm="confirm", q_pair="degraded"
    )

    result = grade(candidate)

    assert result is not None
    assert result.level == "pending"
    assert result.rule == "R2"
    assert result.capped_by_quality is True
    assert "quality_degraded" in result.reason_codes


def test_r2_double_source_confirmed_is_high() -> None:
    result = grade(_candidate(support={"vi", "ir"}, n_independent=2, vlm="confirm"))

    assert result is not None
    assert result.level == "high"
    assert result.rule == "R2"


def test_r3_double_source_unreviewed_is_mid() -> None:
    result = grade(_candidate(support={"vi", "ir"}, n_independent=2, vlm="unknown"))

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R3"


def test_r4_single_source_confirmed_is_high() -> None:
    result = grade(_candidate(support={"ir"}, n_independent=1, vlm="confirm"))

    assert result is not None
    assert result.level == "high"
    assert result.rule == "R4"


def test_r5_single_source_fused_unreviewed_is_mid() -> None:
    result = grade(
        _candidate(support={"ir"}, n_independent=1, vlm="unknown", fused=True)
    )

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R5"


def test_r6_single_source_unfused_unreviewed_is_pending() -> None:
    result = grade(_candidate(support={"ir"}, n_independent=1, vlm="unknown"))

    assert result is not None
    assert result.level == "pending"
    assert result.rule == "R6"


def test_r7_deny_downgrades_one_level() -> None:
    result = grade(_candidate(support={"vi", "ir"}, n_independent=2, vlm="deny"))

    assert result is not None
    assert result.level == "pending"  # R3 mid -> pending
    assert result.downgraded_by_vlm is True
    assert "vlm_denied" in result.reason_codes


def test_r7_deny_cannot_go_below_normal() -> None:
    result = grade(_candidate(support={"ir"}, n_independent=1, vlm="deny"))

    assert result is not None
    assert result.level == "normal"  # R6 pending -> normal


def test_unclear_and_not_run_are_neutral() -> None:
    for vlm in ("unclear", "not_run", "skipped_budget"):
        result = grade(_candidate(support={"ir"}, n_independent=1, vlm=vlm))
        assert result is not None
        assert result.level == "pending"
        assert result.rule == "R6"


def test_derived_fused_does_not_lift_r3_to_high() -> None:
    result = grade(
        _candidate(support={"vi", "ir"}, n_independent=2, vlm="unknown", fused=True)
    )

    assert result is not None
    assert result.level == "mid"


def test_derived_without_independent_source_raises() -> None:
    candidate = _candidate(support=set(), n_independent=0, vlm="unknown", fused=True)

    with pytest.raises(DerivedCandidateError):
        grade(candidate)


def test_inconsistent_independent_count_raises() -> None:
    candidate = _candidate(support={"vi"}, n_independent=2, vlm="unknown")

    with pytest.raises(ValueError):
        grade(candidate)


def test_evidence_ids_are_preserved() -> None:
    candidate = _candidate(
        support={"vi", "ir"},
        n_independent=2,
        vlm="confirm",
        evidence_ids=("E-vi", "E-ir"),
    )

    result = grade(candidate)

    assert result is not None
    assert result.evidence_ids == ("E-vi", "E-ir")
