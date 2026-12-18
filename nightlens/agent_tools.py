"""spec 009：agent 只读工具集。

每个工具从 store / catalog 读取数据，统一返回 ToolResult 形状的 dict：
{"ok": bool, "data": ..., "error": str | None}。不写库、不读图像字节、不联网。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nightlens.store import AlarmNotFound, BatchNotFound, BatchStore

TOOL_NAMES = (
    "get_alarm",
    "get_evidence",
    "get_report_summary",
    "list_queue",
    "find_similar",
    "list_reviews",
)

MAX_QUEUE_LIMIT = 20
MAX_SIMILAR_LIMIT = 3


def _ok(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data, "error": None}


def _err(error: str) -> dict[str, Any]:
    return {"ok": False, "data": None, "error": error}


def _alarm_card(
    store: BatchStore, batch_id: str, alarm_id: str
) -> dict[str, Any] | None:
    report = store.report(batch_id)
    for item in report.get("queue", []):
        if item.get("id") == alarm_id:
            return item
    return None


def _evidence_index(
    store: BatchStore, batch_id: str, alarm_id: str, evidence_ids: list[str]
) -> dict[str, dict[str, Any]]:
    detail = store.alarm_detail(batch_id, alarm_id)
    candidate = detail.candidates[0] if detail.candidates else None
    evidence_map = (candidate or {}).get("evidence") or {}
    id_to_kind = {
        str(value): kind for kind, value in evidence_map.items() if value
    }
    return {
        str(evidence_id): {
            "kind": id_to_kind.get(str(evidence_id), "crop"),
        }
        for evidence_id in evidence_ids
    }


class AgentToolbox:
    """6 个固定只读工具；构造时绑定一个 batch_id。"""

    def __init__(
        self,
        store: BatchStore,
        batch_id: str,
        evidence_exists: Callable[[str], bool] | None = None,
    ) -> None:
        self.store = store
        self.batch_id = batch_id
        self._evidence_exists = evidence_exists

    def names(self) -> tuple[str, ...]:
        return TOOL_NAMES

    def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        args = args if isinstance(args, dict) else {}
        handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "get_alarm": self._get_alarm,
            "get_evidence": self._get_evidence,
            "get_report_summary": self._get_report_summary,
            "list_queue": self._list_queue,
            "find_similar": self._find_similar,
            "list_reviews": self._list_reviews,
        }
        handler = handlers.get(name)
        if handler is None:
            return _err("unknown_tool")
        try:
            return handler(args)
        except (BatchNotFound, AlarmNotFound):
            return _err("not_found")

    def _get_alarm(self, args: dict[str, Any]) -> dict[str, Any]:
        alarm_id = str(args.get("alarm_id") or "")
        if not alarm_id:
            return _err("missing_alarm_id")
        card = _alarm_card(self.store, self.batch_id, alarm_id)
        if card is None:
            return _err("alarm_not_found")
        try:
            detail = self.store.alarm_detail(self.batch_id, alarm_id)
        except AlarmNotFound:
            return _err("alarm_not_found")
        candidate = detail.candidates[0] if detail.candidates else None
        evidence_ids = [str(item) for item in card.get("evidence_ids") or []]
        return _ok(
            {
                "alarm": {
                    "id": alarm_id,
                    "level": card.get("level"),
                    "rank": card.get("rank"),
                    "reason_codes": list(card.get("reason_codes") or []),
                    "evidence_ids": evidence_ids,
                },
                "support": (candidate or {}).get("support") or {},
                "derived": (candidate or {}).get("derived") or {},
                "evidence_kinds": _evidence_index(
                    self.store, self.batch_id, alarm_id, evidence_ids
                ),
            }
        )

    def _get_evidence(self, args: dict[str, Any]) -> dict[str, Any]:
        evidence_id = str(args.get("evidence_id") or "")
        if not evidence_id:
            return _err("missing_evidence_id")
        report = self.store.report(self.batch_id)
        for card in report.get("queue") or []:
            if not isinstance(card, dict):
                continue
            if evidence_id not in [str(x) for x in card.get("evidence_ids") or []]:
                continue
            alarm_id = str(card.get("id") or "")
            detail = self.store.alarm_detail(self.batch_id, alarm_id)
            candidate = detail.candidates[0] if detail.candidates else None
            evidence_map = (candidate or {}).get("evidence") or {}
            kind = next(
                (k for k, v in evidence_map.items() if str(v) == evidence_id),
                "crop",
            )
            exists = (
                bool(self._evidence_exists(evidence_id))
                if self._evidence_exists is not None
                else True
            )
            return _ok(
                {
                    "evidence_id": evidence_id,
                    "kind": kind,
                    "exists": exists,
                    "url": f"/api/v1/batches/{self.batch_id}/evidence/{evidence_id}",
                }
            )
        return _err("evidence_not_found")

    def _get_report_summary(self, args: dict[str, Any]) -> dict[str, Any]:
        report = self.store.report(self.batch_id)
        return _ok(
            {
                "counts": report.get("counts") or {},
                "review_budget": report.get("review_budget"),
                "deferred_count": report.get("deferred_count"),
                "over_budget": report.get("over_budget"),
                "suggestion": report.get("suggestion"),
                "queue_length": len(report.get("queue") or []),
            }
        )

    def _list_queue(self, args: dict[str, Any]) -> dict[str, Any]:
        try:
            limit = int(args.get("limit", 5))
        except (TypeError, ValueError):
            return _err("invalid_limit")
        if limit < 1 or limit > MAX_QUEUE_LIMIT:
            return _err("invalid_limit")
        report = self.store.report(self.batch_id)
        queue = sorted(
            (item for item in report.get("queue") or [] if isinstance(item, dict)),
            key=lambda item: int(item.get("rank") or 0),
        )
        return _ok(
            {
                "items": [
                    {
                        "id": item.get("id"),
                        "level": item.get("level"),
                        "rank": item.get("rank"),
                        "reason_codes": list(item.get("reason_codes") or []),
                    }
                    for item in queue[:limit]
                ],
                "total": len(queue),
            }
        )

    def _find_similar(self, args: dict[str, Any]) -> dict[str, Any]:
        alarm_id = str(args.get("alarm_id") or "")
        if not alarm_id:
            return _err("missing_alarm_id")
        try:
            limit = int(args.get("limit", MAX_SIMILAR_LIMIT))
        except (TypeError, ValueError):
            return _err("invalid_limit")
        if limit < 1 or limit > MAX_SIMILAR_LIMIT:
            return _err("invalid_limit")
        report = self.store.report(self.batch_id)
        queue = [
            item for item in report.get("queue") or [] if isinstance(item, dict)
        ]
        current = next((item for item in queue if item.get("id") == alarm_id), None)
        if current is None:
            return _err("alarm_not_found")
        current_codes = set(current.get("reason_codes") or [])
        current_level = current.get("level")
        candidates = []
        for item in queue:
            if item.get("id") == alarm_id:
                continue
            codes = set(item.get("reason_codes") or [])
            shared = sorted(current_codes & codes)
            if shared:
                candidates.append((0, shared, item))
            elif item.get("level") == current_level:
                candidates.append((1, [], item))
        candidates.sort(key=lambda entry: (entry[0], int(entry[2].get("rank") or 0)))
        return _ok(
            {
                "alarm_id": alarm_id,
                "items": [
                    {
                        "id": item.get("id"),
                        "level": item.get("level"),
                        "rank": item.get("rank"),
                        "reason_codes": list(item.get("reason_codes") or []),
                        "matched_on": "reason_code" if shared else "level",
                        "shared_codes": shared,
                    }
                    for _, shared, item in candidates[:limit]
                ],
            }
        )

    def _list_reviews(self, args: dict[str, Any]) -> dict[str, Any]:
        alarm_id = str(args.get("alarm_id") or "")
        if not alarm_id:
            return _err("missing_alarm_id")
        try:
            self.store.alarm_detail(self.batch_id, alarm_id)
            reviews = self.store.reviews_for_alarm(alarm_id)
        except AlarmNotFound:
            return _err("alarm_not_found")
        ordered = sorted(
            reviews, key=lambda review: (review.created_at, review.id), reverse=True
        )
        return _ok(
            {
                "alarm_id": alarm_id,
                "items": [
                    {
                        "id": review.id,
                        "verdict": review.verdict,
                        "note": review.note,
                        "reviewer": review.reviewer,
                        "created_at": review.created_at,
                        "report_version": review.report_version,
                    }
                    for review in ordered
                ],
            }
        )


__all__ = ["MAX_QUEUE_LIMIT", "MAX_SIMILAR_LIMIT", "TOOL_NAMES", "AgentToolbox"]
