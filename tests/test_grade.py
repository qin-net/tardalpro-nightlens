"""规则定级 R0–R7。

契约（003 规格 3.1）：定级只用检测证据，VLM 只做加减一档，不是判决者。
R2 双源 ∧ IoU≥0.5 → 高；R3 双源 ∧ 未对齐 → 中；R4 单源 ∧ 派生 → 中；
R5 单源 ∧ 无派生 → 待确认；R6 确认 +1；R7 否认 −1；R1 质量降级封顶。
"""

import pytest

from nightlens.grade import (
    DerivedCandidateError,
    GradeCandidate,
    grade,
    iou,
)

BOX = (0.0, 0.0, 10.0, 10.0)


def _candidate(
    *,
    support: set[str],
    n_independent: int | None = None,
    vlm: str = "not_run",
    fused: bool = False,
    q_pair: str = "ok",
    boxes: dict[str, tuple[float, float, float, float]] | None = None,
    evidence_ids: tuple[str, ...] = (),
) -> GradeCandidate:
    return GradeCandidate(
        id="C1",
        q_pair=q_pair,
        support=frozenset(support),
        support_boxes=tuple((boxes or {}).items()),
        derived_fused=fused,
        n_independent=len(support) if n_independent is None else n_independent,
        vlm=vlm,
        evidence_ids=evidence_ids,
    )


# --- R0 / R1 ---------------------------------------------------------------


def test_r0_reject_generates_no_alarm() -> None:
    candidate = _candidate(support={"vi", "ir"}, q_pair="reject")

    assert grade(candidate) is None


def test_r1_degraded_caps_matched_pair_to_pending() -> None:
    result = grade(
        _candidate(
            support={"vi", "ir"},
            q_pair="degraded",
            boxes={"vi": BOX, "ir": BOX},
        )
    )

    assert result is not None
    assert result.level == "pending"
    assert result.rule == "R1"
    assert result.capped_by_quality is True
    assert "quality_degraded" in result.reason_codes


# --- R2 / R3：双源 ---------------------------------------------------------


def test_r2_matched_pair_is_high_without_vlm() -> None:
    """关键回归：没有 VLM 也必须能出「高」，否则真实批次永远是空的高危队列。"""

    result = grade(
        _candidate(
            support={"vi", "ir"},
            vlm="not_run",
            boxes={"vi": BOX, "ir": BOX},
        )
    )

    assert result is not None
    assert result.level == "high"
    assert result.rule == "R2"
    assert "double_source_matched" in result.reason_codes


def test_r2_iou_threshold_is_inclusive() -> None:
    half = (0.0, 0.0, 5.0, 10.0)  # 与 BOX 的 IoU 恰好 0.5
    assert iou(BOX, half) == pytest.approx(0.5)

    result = grade(
        _candidate(support={"vi", "ir"}, boxes={"vi": BOX, "ir": half})
    )

    assert result is not None
    assert result.level == "high"


def test_r3_shifted_pair_is_mid() -> None:
    shifted = (6.0, 0.0, 16.0, 10.0)  # IoU = 40/160 = 0.25

    result = grade(
        _candidate(support={"vi", "ir"}, boxes={"vi": BOX, "ir": shifted})
    )

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R3"
    assert "double_source_misaligned" in result.reason_codes


def test_r3_missing_boxes_do_not_assume_match() -> None:
    """没有框就不能假设对齐；宁可判中危，也不能凭空造出高危。"""

    result = grade(_candidate(support={"vi", "ir"}, boxes={}))

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R3"


def test_r3_disjoint_boxes_are_mid() -> None:
    far = (100.0, 100.0, 200.0, 200.0)

    result = grade(_candidate(support={"vi", "ir"}, boxes={"vi": BOX, "ir": far}))

    assert result is not None
    assert result.level == "mid"


# --- R4 / R5：单源 ---------------------------------------------------------


def test_r4_single_source_fused_is_mid() -> None:
    result = grade(_candidate(support={"ir"}, fused=True))

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R4"
    assert "single_source_fused" in result.reason_codes


def test_r5_single_source_unfused_is_pending() -> None:
    result = grade(_candidate(support={"ir"}))

    assert result is not None
    assert result.level == "pending"
    assert result.rule == "R5"
    assert "single_source_unfused" in result.reason_codes


def test_single_source_confirmed_cannot_reach_high() -> None:
    """旧 R4「单源 + VLM 确认 → 高」被移除；单源最高只能到中。"""

    result = grade(_candidate(support={"ir"}, vlm="confirm"))

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R6"


# --- R6 / R7：VLM 只做加减一档 ---------------------------------------------


def test_r6_confirm_lifts_one_level() -> None:
    result = grade(_candidate(support={"vi"}, vlm="confirm", fused=True))

    assert result is not None
    assert result.level == "high"
    assert result.rule == "R6"
    assert "vlm_confirmed" in result.reason_codes


def test_r6_confirm_cannot_exceed_high() -> None:
    result = grade(
        _candidate(support={"vi", "ir"}, vlm="confirm", boxes={"vi": BOX, "ir": BOX})
    )

    assert result is not None
    assert result.level == "high"


def test_r7_deny_lowers_one_level() -> None:
    result = grade(
        _candidate(support={"vi", "ir"}, vlm="deny", boxes={"vi": BOX, "ir": BOX})
    )

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R7"
    assert result.downgraded_by_vlm is True
    assert "vlm_denied" in result.reason_codes


def test_r7_deny_cannot_go_below_normal() -> None:
    result = grade(_candidate(support={"ir"}, vlm="deny"))

    assert result is not None
    assert result.level == "normal"


def test_r1_cap_wins_over_r6_lift() -> None:
    result = grade(
        _candidate(
            support={"vi", "ir"},
            q_pair="degraded",
            vlm="confirm",
            boxes={"vi": BOX, "ir": BOX},
        )
    )

    assert result is not None
    assert result.level == "pending"
    assert result.rule == "R1"


def test_neutral_vlm_states_do_not_change_level() -> None:
    for vlm in ("unclear", "not_run", "skipped_budget", "unknown"):
        result = grade(_candidate(support={"ir"}, vlm=vlm))
        assert result is not None
        assert result.level == "pending"
        assert result.rule == "R5"


# --- 不变量 ----------------------------------------------------------------


def test_derived_never_lifts_a_dual_source_mismatch() -> None:
    shifted = (6.0, 0.0, 16.0, 10.0)

    result = grade(
        _candidate(
            support={"vi", "ir"}, fused=True, boxes={"vi": BOX, "ir": shifted}
        )
    )

    assert result is not None
    assert result.level == "mid"
    assert result.rule == "R3"


def test_derived_without_independent_source_raises() -> None:
    candidate = _candidate(support=set(), fused=True)

    with pytest.raises(DerivedCandidateError):
        grade(candidate)


def test_inconsistent_independent_count_raises() -> None:
    candidate = _candidate(support={"vi"}, n_independent=2)

    with pytest.raises(ValueError):
        grade(candidate)


def test_box_for_unknown_source_raises() -> None:
    candidate = _candidate(support={"vi"}, boxes={"vi": BOX, "ir": BOX})

    with pytest.raises(ValueError):
        grade(candidate)


def test_malformed_box_raises() -> None:
    candidate = _candidate(
        support={"vi", "ir"},
        boxes={"vi": (0.0, 0.0, 10.0), "ir": BOX},  # type: ignore[dict-item]
    )

    with pytest.raises(ValueError):
        grade(candidate)


def test_evidence_ids_are_preserved() -> None:
    candidate = _candidate(
        support={"vi", "ir"},
        boxes={"vi": BOX, "ir": BOX},
        evidence_ids=("E-vi", "E-ir"),
    )

    result = grade(candidate)

    assert result is not None
    assert result.evidence_ids == ("E-vi", "E-ir")
