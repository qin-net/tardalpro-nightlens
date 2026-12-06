"""排序与复核预算：高风险必进队，超预算给出优先建议。"""

from __future__ import annotations

from dataclasses import dataclass

from nightlens.grade import LEVELS

_SOURCE_PRIORITY = {
    frozenset({"ir"}): 0,
    frozenset({"vi", "ir"}): 1,
}
_DEFAULT_SOURCE_PRIORITY = 2


@dataclass(frozen=True)
class RankItem:
    id: str
    level: str
    support: frozenset[str]
    box_area: float = 0.0
    ts: str = ""


@dataclass(frozen=True)
class RankResult:
    queue: tuple[RankItem, ...]
    deferred: tuple[RankItem, ...]
    normal: tuple[RankItem, ...]
    over_budget: bool
    suggestion: str | None


def _source_priority(item: RankItem) -> int:
    return _SOURCE_PRIORITY.get(item.support, _DEFAULT_SOURCE_PRIORITY)


def _sort_key(item: RankItem) -> tuple[float, int, float, str, str]:
    return (
        -LEVELS.index(item.level),
        _source_priority(item),
        -item.box_area,
        item.ts,
        item.id,
    )


def rank(items: list[RankItem], budget: int = 20) -> RankResult:
    """按等级、单源红外、框面积、时间排序，并套复核预算。"""
    ordered = sorted(items, key=_sort_key)
    high = [item for item in ordered if item.level == "high"]
    rest = [item for item in ordered if item.level != "high"]
    normal = [item for item in rest if item.level == "normal"]
    reviewable = [item for item in rest if item.level in {"mid", "pending"}]

    remaining = max(budget - len(high), 0)
    queue = high + reviewable[:remaining]
    deferred = reviewable[remaining:]
    over_budget = len(high) > budget
    suggestion = None
    if over_budget:
        priority_ids = "/".join(item.id for item in high[:3])
        suggestion = f"今晚超预算，建议优先 {priority_ids}"

    return RankResult(
        queue=tuple(queue),
        deferred=tuple(deferred),
        normal=tuple(normal),
        over_budget=over_budget,
        suggestion=suggestion,
    )
