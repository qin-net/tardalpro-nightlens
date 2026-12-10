"""NL-16 三类固定追问：只读报告与证据，证据不足则拒答。

回答模板是确定的：同一输入重复问得到逐字节相同的答案。这里不调用模型、
不读网络，也不补写事实。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from nightlens.grade import iou

QUESTION_KINDS = ("grade_reason", "evidence_location", "priority")

LEVEL_LABELS = {
    "high": "高",
    "mid": "中",
    "pending": "待确认",
    "normal": "正常",
}

#: 理由码 -> (规则编号, 人话说明)。与 grade.py 的 _CODE 一一对应。
REASONS = {
    "double_source_matched": ("R2", "双源命中且位置重合"),
    "double_source_misaligned": ("R3", "双源命中但位置不一致"),
    "single_source_fused": ("R4", "单源命中，存在融合派生"),
    "single_source_unfused": ("R5", "单源命中，无融合派生"),
    "vlm_confirmed": ("R6", "已确认，等级升一档"),
    "vlm_denied": ("R7", "已否认，等级降一档"),
    "quality_degraded": ("R1", "配对质量降级，封顶待确认"),
}


@dataclass(frozen=True)
class AnswerRef:
    type: str
    id: str


@dataclass(frozen=True)
class Answer:
    answer: str
    refs: tuple[AnswerRef, ...] = ()
    refused: bool = False
    missing: tuple[str, ...] = ()


def _refused(message: str, missing: list[str]) -> Answer:
    return Answer(message, refused=True, missing=tuple(missing))


def _level(value: Any) -> str:
    key = str(value or "")
    return LEVEL_LABELS.get(key, key or "未知")


def _boxes(candidate: dict[str, Any] | None) -> dict[str, tuple[float, ...]]:
    support = (candidate or {}).get("support") or {}
    boxes: dict[str, tuple[float, ...]] = {}
    for source in ("vi", "ir"):
        hit = support.get(source) or {}
        box = hit.get("box") if isinstance(hit, dict) else None
        if isinstance(box, (list, tuple)) and len(box) == 4:
            try:
                boxes[source] = tuple(float(value) for value in box)
            except (TypeError, ValueError):
                continue
    return boxes


def _grade_reason(
    alarm: dict[str, Any],
    candidate: dict[str, Any] | None,
) -> Answer:
    codes = [str(code) for code in alarm.get("reason_codes") or []]
    if not codes:
        return _refused("证据不足，无法解释定级。", ["reason_codes"])

    unknown = [code for code in codes if code not in REASONS]
    if unknown:
        return _refused(
            "证据不足，无法解释定级。",
            [f"reason_codes:{code}" for code in unknown],
        )

    evidence_ids = [str(item) for item in alarm.get("evidence_ids") or []]
    if not evidence_ids:
        return _refused("证据不足，无法解释定级。", ["evidence_ids"])

    rules = list(dict.fromkeys(REASONS[code][0] for code in codes))
    facts = "；".join(REASONS[code][1] for code in codes)
    boxes = _boxes(candidate)
    iou_text = ""
    if "vi" in boxes and "ir" in boxes:
        value = iou(boxes["vi"], boxes["ir"])  # type: ignore[arg-type]
        iou_text = f"双源框 IoU {value:.2f}。"

    text = (
        f"{_level(alarm.get('level'))}，按 {' + '.join(rules)}（{facts}）。"
        f"{iou_text}证据：{'、'.join(evidence_ids)}。"
    )
    refs = tuple(AnswerRef("rule", rule) for rule in rules) + tuple(
        AnswerRef("evidence", evidence_id) for evidence_id in evidence_ids
    )
    return Answer(text, refs=refs)


def _evidence_location(
    alarm: dict[str, Any],
    candidate: dict[str, Any] | None,
    evidence_index: dict[str, Any] | None,
) -> Answer:
    evidence_ids = [str(item) for item in alarm.get("evidence_ids") or []]
    if not evidence_ids:
        return _refused("证据不足，无法给出位置。", ["evidence_ids"])

    index = evidence_index or {}
    boxes = _boxes(candidate)
    batch_id = str(alarm.get("batch_id") or "")
    missing: list[str] = []
    parts: list[str] = []
    refs: list[AnswerRef] = []
    for evidence_id in evidence_ids:
        meta = index.get(evidence_id)
        if not isinstance(meta, dict) or not meta.get("exists"):
            missing.append(f"evidence:{evidence_id}")
            continue
        kind = str(meta.get("kind") or "")
        if kind == "derived":
            missing.append(f"independent_evidence:{evidence_id}")
            continue
        box = boxes.get(kind) if kind in ("vi", "ir") else None
        if kind in ("vi", "ir") and box is None:
            missing.append(f"box:{kind}")
            continue
        url = (
            f"/api/v1/batches/{quote(batch_id, safe='')}"
            f"/evidence/{quote(evidence_id, safe='')}"
        )
        label = {"vi": "可见光", "ir": "红外", "crop": "裁剪"}.get(kind, "证据")
        detail = f"{label}：{evidence_id}，地址 {url}"
        if box is not None:
            detail += "，框 " + ",".join(f"{value:g}" for value in box)
        parts.append(detail)
        refs.append(AnswerRef("evidence", evidence_id))

    if missing:
        return _refused("证据不足，无法给出位置。", missing)
    return Answer("；".join(parts) + "。", refs=tuple(refs))


def _priority(report: dict[str, Any]) -> Answer:
    missing = [
        key
        for key in ("queue", "review_budget", "deferred_count")
        if key not in report
    ]
    if missing:
        return _refused("报告字段不足，无法排序。", missing)

    queue = [item for item in report.get("queue") or [] if isinstance(item, dict)]
    queue.sort(key=lambda item: int(item.get("rank") or 0))
    if not queue:
        return Answer("本批无可疑目标。", refs=(AnswerRef("report", "queue"),))

    top = queue[:3]
    parts = [
        f"{item.get('id')}（{_level(item.get('level'))}）" for item in top
    ]
    text = (
        "先看 " + "、".join(parts) + "；"
        f"预算 {int(report['review_budget'])} 条，"
        f"队列 {len(queue)} 条，"
        f"推迟 {int(report['deferred_count'])} 条。"
    )
    suggestion = report.get("suggestion")
    if report.get("over_budget") and suggestion:
        text += f" {suggestion}"

    refs = tuple(AnswerRef("queue", str(item.get("id"))) for item in top) + (
        AnswerRef("report", "review_budget"),
        AnswerRef("report", "deferred_count"),
    )
    return Answer(text, refs=refs)


def answer(
    kind: str,
    alarm: dict[str, Any],
    report: dict[str, Any],
    candidate: dict[str, Any] | None = None,
    evidence_index: dict[str, Any] | None = None,
) -> Answer:
    """回答三类固定问题；未知问法直接报错，由 API 映射为 422。"""
    if kind not in QUESTION_KINDS:
        raise ValueError(
            f"question must be one of {QUESTION_KINDS}, got {kind!r}"
        )
    if kind == "grade_reason":
        return _grade_reason(alarm, candidate)
    if kind == "evidence_location":
        return _evidence_location(alarm, candidate, evidence_index)
    return _priority(report)


__all__ = [
    "QUESTION_KINDS",
    "REASONS",
    "Answer",
    "AnswerRef",
    "answer",
]
