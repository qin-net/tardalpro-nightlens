"""规则定级 R0–R7。

契约（003 规格 3.1）：定级只用检测证据；VLM 只做「加减一档」，不是判决者。
R2 双源 ∧ IoU≥0.5 → 高；R3 双源 ∧ 未对齐 → 中；R4 单源 ∧ 派生 → 中；
R5 单源 ∧ 无派生 → 待确认；R6 确认 +1；R7 否认 −1；R1 质量降级封顶。
"""

from __future__ import annotations

from dataclasses import dataclass, field

LEVELS = ("normal", "pending", "mid", "high")

#: 双源框重合度达到该值才认为两条独立通道指向同一目标。
IOU_MATCH = 0.5

Box = tuple[float, float, float, float]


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
    #: (source, box) 对；frozen dataclass 用元组而不是 dict 以便可哈希。
    support_boxes: tuple[tuple[str, Box], ...] = field(default=())

    def boxes(self) -> dict[str, Box]:
        return dict(self.support_boxes)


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


def _step(level: str, delta: int) -> str:
    return LEVELS[max(0, min(len(LEVELS) - 1, _rank(level) + delta))]


def iou(a: Box, b: Box) -> float:
    """交并比；退化框（面积为 0）按 0 处理，避免除零。"""
    inter_w = min(a[2], b[2]) - max(a[0], b[0])
    inter_h = min(a[3], b[3]) - max(a[1], b[1])
    if inter_w <= 0 or inter_h <= 0:
        return 0.0
    inter = inter_w * inter_h
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    if union <= 0:
        return 0.0
    return inter / union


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
    boxes = candidate.boxes()
    for source, box in boxes.items():
        if source not in candidate.support:
            raise ValueError(
                f"{candidate.id}: box for unknown source {source!r}"
            )
        if len(box) != 4:
            raise ValueError(f"{candidate.id}: box for {source!r} must have 4 values")


def _independent(candidate: GradeCandidate) -> set[str]:
    return {source for source in candidate.support if source in ("vi", "ir")}


def _base(candidate: GradeCandidate) -> tuple[str, str]:
    independent = _independent(candidate)
    has_vi = "vi" in independent
    has_ir = "ir" in independent

    if not has_vi and not has_ir:
        raise ValueError(f"{candidate.id}: candidate has no independent source")

    if has_vi and has_ir:
        boxes = candidate.boxes()
        vi_box, ir_box = boxes.get("vi"), boxes.get("ir")
        if vi_box is None or ir_box is None:
            # 缺框不能假设对齐：宁可中危，也不凭空造高危。
            return "mid", "R3"
        if iou(vi_box, ir_box) >= IOU_MATCH:
            return "high", "R2"
        return "mid", "R3"

    if candidate.derived_fused:
        return "mid", "R4"
    return "pending", "R5"


_CODE = {
    "R2": "double_source_matched",
    "R3": "double_source_misaligned",
    "R4": "single_source_fused",
    "R5": "single_source_unfused",
}


def grade(candidate: GradeCandidate) -> GradeResult | None:
    """按 R0–R7 定级；reject 不生成告警，degraded 最终封顶「待确认」。"""
    _validate(candidate)
    if candidate.q_pair == "reject":
        return None

    level, base_rule = _base(candidate)
    rule = base_rule
    codes = [_CODE[base_rule]]

    vlm_state = _vlm_state(candidate.vlm)
    downgraded = False
    if vlm_state == "confirm":
        lifted = _step(level, +1)
        if lifted != level:
            level, rule = lifted, "R6"
            codes.append("vlm_confirmed")
    elif vlm_state == "deny":
        lowered = _step(level, -1)
        if lowered != level:
            level, rule = lowered, "R7"
        downgraded = True
        codes.append("vlm_denied")

    capped = candidate.q_pair == "degraded"
    if capped:
        capped_level = _lower(level, "pending")
        if capped_level != level:
            rule = "R1"
        level = capped_level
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
