"""VI ↔ IR 框关联；融合框只做派生命中回填，不独立成候选。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Literal

BoxTuple = tuple[float, float, float, float]
Source = Literal["vi", "ir", "fused"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Box:
    box: BoxTuple
    score: float
    cls: str
    source: Source


@dataclass(frozen=True)
class SupportHit:
    box: BoxTuple
    score: float
    cls: str


@dataclass(frozen=True)
class Candidate:
    id: str
    clip_id: str
    support: dict[str, SupportHit]
    derived: dict[str, bool]
    n_independent: int
    thr_used: dict[str, float]
    calibrated: bool


@dataclass(frozen=True)
class AssociateConfig:
    iou_threshold: float = 0.3
    max_center_distance: float = 40.0
    min_box_side: float = 8.0
    vi_thr: float = 0.35
    ir_thr: float = 0.30
    calibrated: bool = False


def _area(box: BoxTuple) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _iou(a: BoxTuple, b: BoxTuple) -> float:
    inter_w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    inter_h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    intersection = inter_w * inter_h
    union = _area(a) + _area(b) - intersection
    return intersection / union if union > 0 else 0.0


def _center(box: BoxTuple) -> tuple[float, float]:
    return (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0


def _distance(a: BoxTuple, b: BoxTuple) -> float:
    ax, ay = _center(a)
    bx, by = _center(b)
    return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5


def _min_side(box: BoxTuple) -> float:
    return min(box[2] - box[0], box[3] - box[1])


def _union(boxes: list[BoxTuple]) -> BoxTuple:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _overlaps(a: BoxTuple, b: BoxTuple) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _hit(box: Box) -> SupportHit:
    return SupportHit(box=box.box, score=box.score, cls=box.cls)


def _candidate(
    clip_id: str,
    support: dict[str, SupportHit],
    fused: list[Box],
    config: AssociateConfig,
) -> Candidate:
    union = _union([hit.box for hit in support.values()])
    fused_hit = any(_overlaps(box.box, union) for box in fused)
    thr_used = {
        source: config.vi_thr if source == "vi" else config.ir_thr
        for source in support
    }
    return Candidate(
        id="",
        clip_id=clip_id,
        support=support,
        derived={"fused": fused_hit},
        n_independent=len(support),
        thr_used=thr_used,
        calibrated=config.calibrated,
    )


def associate(
    vi_boxes: list[Box],
    ir_boxes: list[Box],
    fused_boxes: list[Box],
    *,
    clip_id: str = "clip",
    config: AssociateConfig | None = None,
) -> list[Candidate]:
    """按类别一致 + IoU/中心距贪心匹配 VI 与 IR；单源保留，派生视图不投票。"""
    cfg = config or AssociateConfig()
    vis = [box for box in vi_boxes if _min_side(box.box) >= cfg.min_box_side]
    irs = [box for box in ir_boxes if _min_side(box.box) >= cfg.min_box_side]

    scored: list[tuple[float, float, int, int]] = []
    for i, vi in enumerate(vis):
        for j, ir in enumerate(irs):
            if vi.cls != ir.cls:
                continue
            overlap = _iou(vi.box, ir.box)
            distance = _distance(vi.box, ir.box)
            if overlap < cfg.iou_threshold and distance > cfg.max_center_distance:
                continue
            scored.append((-overlap, distance, i, j))
    scored.sort()

    used_vi: set[int] = set()
    used_ir: set[int] = set()
    matches: list[tuple[Box, Box]] = []
    for _, _, i, j in scored:
        if i in used_vi or j in used_ir:
            continue
        used_vi.add(i)
        used_ir.add(j)
        matches.append((vis[i], irs[j]))

    candidates: list[Candidate] = []
    for vi, ir in matches:
        candidates.append(_candidate(clip_id, {"vi": _hit(vi), "ir": _hit(ir)}, fused_boxes, cfg))
    for i, vi in enumerate(vis):
        if i not in used_vi:
            candidates.append(_candidate(clip_id, {"vi": _hit(vi)}, fused_boxes, cfg))
    for j, ir in enumerate(irs):
        if j not in used_ir:
            candidates.append(_candidate(clip_id, {"ir": _hit(ir)}, fused_boxes, cfg))

    for box in fused_boxes:
        if not any(
            _overlaps(box.box, _union([hit.box for hit in candidate.support.values()]))
            for candidate in candidates
        ):
            logger.info("derived_only: %s", box.box)

    candidates.sort(key=lambda candidate: _union([h.box for h in candidate.support.values()]))
    return [
        replace(candidate, id=f"{clip_id}-{index}")
        for index, candidate in enumerate(candidates, start=1)
    ]
