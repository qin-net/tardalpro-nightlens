"""复核回写：追加 reviews、按最后一次结论重算，并保留历史。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from nightlens.grade import GradeCandidate, GradeResult, grade

VERDICTS = ("confirm", "reject", "note")
_VERDICT_TO_VLM = {"confirm": "confirm", "reject": "deny"}


class InvalidVerdictError(ValueError):
    """verdict 不在 confirm/reject/note 内。"""


@dataclass(frozen=True)
class Review:
    id: str
    alarm_id: str
    verdict: str
    note: str = ""
    reviewer: str = ""
    created_at: str = ""
    report_version: int = 0


def _validate(review: Review) -> None:
    if review.verdict not in VERDICTS:
        raise InvalidVerdictError(
            f"{review.id}: invalid verdict {review.verdict!r}, expected one of {VERDICTS}"
        )


def append_review(reviews: tuple[Review, ...], review: Review) -> tuple[Review, ...]:
    """追加一条复核；非法 verdict 不写库，历史保持不变。"""
    _validate(review)
    return (*reviews, review)


def effective_vlm(alarm_id: str, original_vlm: str, reviews: Sequence[Review]) -> str:
    """按时间顺序取最后一次 confirm/reject；note 不改变等级依据。"""
    vlm = original_vlm
    for review in reviews:
        _validate(review)
        if review.alarm_id != alarm_id:
            continue
        if review.verdict in _VERDICT_TO_VLM:
            vlm = _VERDICT_TO_VLM[review.verdict]
    return vlm


def regrade(
    candidate: GradeCandidate,
    reviews: Sequence[Review],
    *,
    alarm_id: str | None = None,
) -> GradeResult | None:
    """把复核结论折算成 VLM 依据后重跑 grade()，规则表仍是唯一来源。"""
    key = alarm_id if alarm_id is not None else candidate.id
    vlm = effective_vlm(key, candidate.vlm, reviews)
    return grade(replace(candidate, vlm=vlm))
