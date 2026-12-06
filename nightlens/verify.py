"""VLM 复核封装：固定问句、四选一解析兜底、单条失败不中断。"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from nightlens.crop import CropResult

logger = logging.getLogger(__name__)

VERIFY_QUESTION = (
    "这张夜间图像里是什么？从 人 / 车 / 动物或热源 / 看不清 中选一个，"
    "不确定就选看不清。"
)
ALLOWED_QUESTIONS = frozenset({VERIFY_QUESTION})

VALID_LABELS = ("person", "vehicle", "animal_or_heat", "unclear")
STATUS_UNKNOWN = "unknown"
STATUS_SKIPPED = "skipped_budget"
DEFAULT_LIMIT = 30

_LABEL_ALIASES = {
    "person": ("person", "human", "行人", "人"),
    "vehicle": ("vehicle", "car", "车辆", "汽车", "车"),
    "animal_or_heat": (
        "animal_or_heat",
        "animal",
        "heat",
        "动物或热源",
        "动物",
        "热源",
    ),
    "unclear": ("unclear", "unknown", "看不清", "不确定", "无法判断"),
}

VlmClient = Callable[[np.ndarray, str], str]


class InvalidQuestionError(ValueError):
    """问句不在允许集合内，拒绝调用模型。"""


@dataclass(frozen=True)
class VerifyItem:
    candidate_id: str
    crop: CropResult


@dataclass(frozen=True)
class VlmObservation:
    label: str
    confidence: str = ""
    desc: str = ""
    raw: str = ""


@dataclass(frozen=True)
class VerifyResult:
    candidate_id: str
    evidence_id: str
    label: str
    confidence: str = ""
    desc: str = ""
    raw: str = ""
    tool_ver: str = ""


def parse_label(text: str) -> str:
    """四选一；匹配到多个类别或一个都没有时归 unclear。"""
    normalized = text.strip().lower()
    if not normalized:
        return "unclear"
    matched = {
        label
        for label, aliases in _LABEL_ALIASES.items()
        if any(alias in normalized for alias in aliases)
    }
    return matched.pop() if len(matched) == 1 else "unclear"


def _strip_fence(text: str) -> str:
    text = text.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def parse_response(raw: str) -> VlmObservation:
    """优先按 JSON 解析；失败按自由文本匹配；始终不抛异常。"""
    if not isinstance(raw, str):
        return VlmObservation(label="unclear", raw="")

    candidate = _strip_fence(raw)
    try:
        payload = json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        payload = None

    if isinstance(payload, dict):
        label_text = str(payload.get("label") or "")
        confidence = str(payload.get("confidence") or "")
        desc = str(payload.get("desc") or "")
    else:
        label_text = candidate
        confidence = ""
        desc = candidate

    return VlmObservation(
        label=parse_label(label_text),
        confidence=confidence,
        desc=desc,
        raw=raw,
    )


def _validate_question(question: str) -> None:
    if question not in ALLOWED_QUESTIONS:
        raise InvalidQuestionError(f"question not allowed: {question!r}")


def _failed(item: VerifyItem, label: str, tool_ver: str) -> VerifyResult:
    return VerifyResult(
        candidate_id=item.candidate_id,
        evidence_id=item.crop.evidence_id,
        label=label,
        tool_ver=tool_ver,
    )


def _verify_item(
    item: VerifyItem, client: VlmClient, question: str, tool_ver: str
) -> VerifyResult:
    try:
        raw = client(item.crop.image, question)
        if not isinstance(raw, str):
            raise TypeError(f"client returned {type(raw).__name__}")
    except Exception as exc:  # noqa: BLE001 — 单条失败按 unknown 继续，不中断整批
        logger.warning(
            "vlm_failed candidate=%s error=%s", item.candidate_id, type(exc).__name__
        )
        return _failed(item, STATUS_UNKNOWN, tool_ver)

    observation = parse_response(raw)
    return VerifyResult(
        candidate_id=item.candidate_id,
        evidence_id=item.crop.evidence_id,
        label=observation.label,
        confidence=observation.confidence,
        desc=observation.desc,
        raw=observation.raw,
        tool_ver=tool_ver,
    )


def verify(
    items: Sequence[VerifyItem],
    client: VlmClient,
    *,
    question: str = VERIFY_QUESTION,
    limit: int = DEFAULT_LIMIT,
    tool_ver: str = "",
) -> tuple[VerifyResult, ...]:
    """逐条复核；预算按候选计数，超出的候选标 skipped_budget。"""
    _validate_question(question)
    seen: set[str] = set()
    results: list[VerifyResult] = []
    for item in items:
        if item.candidate_id not in seen and len(seen) >= limit:
            results.append(_failed(item, STATUS_SKIPPED, tool_ver))
            continue
        seen.add(item.candidate_id)
        results.append(_verify_item(item, client, question, tool_ver))
    return tuple(results)
