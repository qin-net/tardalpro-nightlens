"""规则定级 R0–R7；derived 不得参与定级（R5 是唯一例外）。"""

from __future__ import annotations

from dataclasses import dataclass

LEVELS = ("normal", "pending", "mid", "high")


class DerivedCandidateError(ValueError):
    """derived.fused=true 但没有独立源；派生视图不能独立成候选。"""


@dataclass(frozen=True)
class GradeCandidate:
    id: str
    q_pair: str = "ok"
    support: frozenset[str] = frozenset()
    derived_fused: bool = False
    n_independent: int = 0
    vlm: str = "not_run"
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class GradeResult:
    candidate_id: str
    level: str
    rule: str
    reason_codes: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    capped_by_quality: bool = False
    downgraded_by_vlm: bool = False


def _rank(level: str) -> int:
    return LEVELS.index(level)


def _lower(a: str, b: str) -> str:
    return a if _rank(a) <= _rank(b) else b


def _downgrade(level: str) -> str:
    return LEVELS[max(0, _rank(level) - 1)]


def _vlm_state(vlm: str) -> str:
    if vlm == "confirm":
        return "confirm"
    if vlm == "deny":
        return "deny"
    return "neutral"


def _validate(candidate: GradeCandidate) -> None:
    if candidate.derived_fused and candidate.n_independent == 0:
        raise DerivedCandidateError(
            f"{candidate.id}: derived.fused=true but n_independent=0"
        )
    if candidate.n_independent != len(candidate.support):
        raise ValueError(
            f"{candidate.id}: n_independent={candidate.n_independent} "
            f"but support has {len(candidate.support)} sources"
        )


def _base(candidate: GradeCandidate, vlm_state: str) -> tuple[str, str, str]:
    has_vi = "vi" in candidate.support
    has_ir = "ir" in candidate.support

    if has_vi and has_ir:
        if vlm_state == "confirm":
            return "high", "R2", "double_source_confirmed"
        return "mid", "R3", "double_source_unreviewed"

    if not has_vi and not has_ir:
        raise ValueError(f"{candidate.id}: candidate has no independent source")

    if vlm_state == "confirm":
        return "high", "R4", "single_source_confirmed"
    if candidate.derived_fused:
        return "mid", "R5", "single_source_fused"
    return "pending", "R6", "single_source_unfused"


def grade(candidate: GradeCandidate) -> GradeResult | None:
    """按 R0–R7 定级；reject 不生成告警，degraded 最终封顶「待确认」。"""
    _validate(candidate)
    if candidate.q_pair == "reject":
        return None

    vlm_state = _vlm_state(candidate.vlm)
    # R7 是在 R2–R6 结果上降级，所以 deny 先按中性求基础等级。
    base_vlm_state = "neutral" if vlm_state == "deny" else vlm_state
    level, rule, code = _base(candidate, base_vlm_state)

    codes = [code]
    downgraded = vlm_state == "deny"
    if downgraded:
        level = _downgrade(level)
        codes.append("vlm_denied")

    capped = candidate.q_pair == "degraded"
    if capped:
        level = _lower(level, "pending")
        codes.append("quality_degraded")

    return GradeResult(
        candidate_id=candidate.id,
        level=level,
        rule=rule,
        reason_codes=tuple(codes),
        evidence_ids=candidate.evidence_ids,
        capped_by_quality=capped,
        downgraded_by_vlm=downgraded,
    )
