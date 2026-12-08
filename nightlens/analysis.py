"""只读统计：双源候选的框重合度分布（D-018 之后决定「高」的只有这一项）。

不参与主链路，不写任何产物；供 Windows 演示机上一条命令带回数据。
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nightlens.grade import IOU_MATCH, iou


@dataclass(frozen=True)
class IouRow:
    candidate_id: str
    clip_id: str
    q_pair: str
    vi_box: tuple[float, float, float, float]
    ir_box: tuple[float, float, float, float]
    value: float

    @property
    def matched(self) -> bool:
        return self.value >= IOU_MATCH

    @property
    def level_hint(self) -> str:
        if self.q_pair == "degraded":
            return "pending"
        return "high" if self.matched else "mid"


def _jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    text = Path(path).read_text(encoding="utf-8")
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        payload = json.loads(line)
        if not isinstance(payload, dict):
            raise TypeError(f"{path}:{number}: expected a JSON object")
        rows.append(payload)
    return rows


def _box(raw: Any, *, candidate_id: str, source: str) -> tuple[float, float, float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ValueError(f"{candidate_id}: support[{source!r}].box must have 4 values")
    x1, y1, x2, y2 = (float(value) for value in raw)
    return (x1, y1, x2, y2)


def dual_source_iou(
    pairs_path: Path | str, candidates_path: Path | str
) -> list[IouRow]:
    """只统计同时有 VI 与 IR 独立源的候选；单源与派生不参与。"""
    q_by_clip = {row["clip_id"]: row.get("q_pair", "ok") for row in _jsonl(Path(pairs_path))}
    rows: list[IouRow] = []
    for candidate in _jsonl(Path(candidates_path)):
        candidate_id = str(candidate.get("id", ""))
        support = candidate.get("support")
        if not isinstance(support, dict):
            continue
        if "vi" not in support or "ir" not in support:
            continue
        vi_box = _box(support["vi"].get("box"), candidate_id=candidate_id, source="vi")
        ir_box = _box(support["ir"].get("box"), candidate_id=candidate_id, source="ir")
        clip_id = str(candidate.get("clip_id", ""))
        rows.append(
            IouRow(
                candidate_id=candidate_id,
                clip_id=clip_id,
                q_pair=str(q_by_clip.get(clip_id, "ok")),
                vi_box=vi_box,
                ir_box=ir_box,
                value=iou(vi_box, ir_box),
            )
        )
    return rows


def write_csv(rows: Iterable[IouRow], path: Path | str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["candidate_id", "clip_id", "q_pair", "iou", "matched", "level_hint",
             "vi_box", "ir_box"]
        )
        for row in rows:
            writer.writerow(
                [
                    row.candidate_id,
                    row.clip_id,
                    row.q_pair,
                    f"{row.value:.4f}",
                    int(row.matched),
                    row.level_hint,
                    list(row.vi_box),
                    list(row.ir_box),
                ]
            )
    return target


def summarize(rows: Iterable[IouRow]) -> dict[str, Any]:
    items = list(rows)
    values = sorted(row.value for row in items)
    if not values:
        return {"dual_source": 0, "matched": 0, "min": None, "median": None, "max": None}

    def _pct(p: float) -> float:
        index = min(len(values) - 1, round(p * (len(values) - 1)))
        return values[index]

    return {
        "dual_source": len(items),
        "matched": sum(1 for row in items if row.matched),
        "min": round(values[0], 4),
        "p25": round(_pct(0.25), 4),
        "median": round(_pct(0.5), 4),
        "p75": round(_pct(0.75), 4),
        "max": round(values[-1], 4),
        "threshold": IOU_MATCH,
    }
