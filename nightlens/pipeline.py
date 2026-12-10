"""切片间胶水：002 候选 → 003 定级输入，定级结论 → 告警卡。"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2

from nightlens.associate import Candidate, SupportHit
from nightlens.crop import crop_candidate, save_crop
from nightlens.grade import GradeCandidate, GradeResult, grade
from nightlens.rank import RankItem, rank
from nightlens.report import LEVELS as REPORT_LEVELS
from nightlens.report import (
    AlarmCard,
    Anomaly,
    ReportData,
    render_report,
    write_report,
)


def to_grade_candidate(
    candidate: Candidate,
    *,
    q_pair: str,
    vlm: str = "not_run",
    evidence_ids: Sequence[str] = (),
) -> GradeCandidate:
    """只把 VI/IR 独立源放进 support；fused 仅映射到 derived_fused。"""
    boxes = tuple(
        (
            source,
            (
                float(hit.box[0]),
                float(hit.box[1]),
                float(hit.box[2]),
                float(hit.box[3]),
            ),
        )
        for source, hit in candidate.support.items()
        if source in ("vi", "ir")
    )
    return GradeCandidate(
        id=candidate.id,
        q_pair=q_pair,
        support=frozenset(candidate.support),
        derived_fused=bool(candidate.derived.get("fused", False)),
        n_independent=candidate.n_independent,
        vlm=vlm,
        evidence_ids=tuple(dict.fromkeys(evidence_ids)),
        support_boxes=boxes,
    )


def to_alarm(result: GradeResult, *, rank: int) -> AlarmCard:
    return AlarmCard(
        id=f"AL-{result.candidate_id}",
        level=result.level,
        candidate_ids=(result.candidate_id,),
        evidence_ids=result.evidence_ids,
        reason_codes=result.reason_codes,
        rank=rank,
    )


@dataclass(frozen=True)
class ReportOutcome:
    exit_code: int
    message: str
    json_path: Path | None = None
    md_path: Path | None = None
    counts: dict[str, int] = field(default_factory=dict)


def load_pairs(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid pairs JSON at line {number}") from exc
        if not isinstance(payload, dict):
            raise ValueError(  # noqa: TRY004 — JSON 行类型不对属于输入错误
                f"pairs row {number} must be a JSON object"
            )
        for key in ("clip_id", "q_pair", "vi_path", "ir_path"):
            if not isinstance(payload.get(key), str) or not payload[key]:
                raise ValueError(f"pairs row {number} has invalid {key!r}")
        reasons = payload.get("reasons", [])
        if not isinstance(reasons, list) or not all(
            isinstance(reason, str) for reason in reasons
        ):
            raise ValueError(f"pairs row {number} has invalid 'reasons'")
        ts = payload.get("ts", "")
        if not isinstance(ts, str):
            raise ValueError(  # noqa: TRY004 — JSON 行类型不对属于输入错误
                f"pairs row {number} has invalid 'ts'"
            )
        rows.append(payload)
    return rows


def _hit(raw: Any, number: int, source: str) -> SupportHit:
    if not isinstance(raw, dict):
        raise ValueError(  # noqa: TRY004
            f"candidate row {number} has invalid support[{source!r}]"
        )
    box = raw.get("box")
    if (
        not isinstance(box, list)
        or len(box) != 4
        or not all(isinstance(value, (int, float)) for value in box)
    ):
        raise ValueError(
            f"candidate row {number} has invalid support[{source!r}].box"
        )
    score = raw.get("score")
    cls = raw.get("cls")
    if not isinstance(score, (int, float)) or isinstance(score, bool):
        raise ValueError(  # noqa: TRY004
            f"candidate row {number} has invalid support[{source!r}].score"
        )
    if not isinstance(cls, str) or not cls:
        raise ValueError(
            f"candidate row {number} has invalid support[{source!r}].cls"
        )
    x1, y1, x2, y2 = (float(value) for value in box)
    return SupportHit(box=(x1, y1, x2, y2), score=float(score), cls=cls)


def load_candidates(path: Path) -> list[Candidate]:
    candidates: list[Candidate] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid candidates JSON at line {number}") from exc
        if not isinstance(payload, dict):
            raise ValueError(  # noqa: TRY004
                f"candidate row {number} must be a JSON object"
            )
        candidate_id = payload.get("id")
        clip_id = payload.get("clip_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            raise ValueError(
                f"candidate row {number} has invalid 'id'"
            )
        if not isinstance(clip_id, str) or not clip_id:
            raise ValueError(f"candidate row {number} has invalid 'clip_id'")

        support_raw = payload.get("support")
        if not isinstance(support_raw, dict) or not support_raw:
            raise ValueError(f"candidate row {number} has empty 'support'")
        support = {
            source: _hit(raw, number, source)
            for source, raw in support_raw.items()
            if source in ("vi", "ir")
        }
        if not support:
            raise ValueError(f"candidate row {number} has no independent source")

        derived = payload.get("derived", {})
        if not isinstance(derived, dict):
            raise ValueError(  # noqa: TRY004
                f"candidate row {number} has invalid 'derived'"
            )
        n_independent = payload.get("n_independent")
        if not isinstance(n_independent, int) or isinstance(n_independent, bool):
            raise ValueError(  # noqa: TRY004
                f"candidate row {number} has invalid 'n_independent'"
            )
        if n_independent != len(support):
            raise ValueError(
                f"candidate row {number}: n_independent={n_independent} "
                f"but support has {len(support)} sources"
            )
        thr_used = payload.get("thr_used", {})
        if not isinstance(thr_used, dict):
            raise ValueError(  # noqa: TRY004
                f"candidate row {number} has invalid 'thr_used'"
            )
        calibrated = payload.get("calibrated", False)
        if not isinstance(calibrated, bool):
            raise ValueError(  # noqa: TRY004
                f"candidate row {number} has invalid 'calibrated'"
            )

        candidates.append(
            Candidate(
                id=candidate_id,
                clip_id=clip_id,
                support=support,
                derived={"fused": bool(derived.get("fused", False))},
                n_independent=n_independent,
                thr_used={key: float(value) for key, value in thr_used.items()},
                calibrated=calibrated,
            )
        )
    return candidates


def candidate_box_area(candidate: Candidate) -> float:
    boxes = [hit.box for hit in candidate.support.values()]
    if not boxes:
        return 0.0
    x1 = min(box[0] for box in boxes)
    y1 = min(box[1] for box in boxes)
    x2 = max(box[2] for box in boxes)
    y2 = max(box[3] for box in boxes)
    return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def read_manifest_ref(pairs_path: Path) -> str | None:
    manifest = pairs_path.parent / "manifest.json"
    if not manifest.is_file():
        return None
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    runs = payload.get("runs") if isinstance(payload, dict) else None
    if not isinstance(runs, list) or not runs:
        return None
    run_id = runs[-1].get("run_id") if isinstance(runs[-1], dict) else None
    return run_id if isinstance(run_id, str) and run_id else None


def run_report(
    pairs_path: Path,
    candidates_path: Path,
    out_dir: Path,
    *,
    batch_id: str | None = None,
    budget: int = 20,
    manifest_ref: str | None = None,
) -> ReportOutcome:
    """候选表 → 裁剪证据 → 定级排序 → report.json/report.md（无 VLM 模式）。"""
    pairs_path = Path(pairs_path)
    candidates_path = Path(candidates_path)
    if not pairs_path.is_file():
        return ReportOutcome(2, f"未找到 pairs.jsonl: {pairs_path}")
    if not candidates_path.is_file():
        return ReportOutcome(2, f"未找到 candidates.jsonl: {candidates_path}")

    try:
        pairs = load_pairs(pairs_path)
        candidates = load_candidates(candidates_path)
    except ValueError as exc:
        return ReportOutcome(1, f"invalid_input: {exc}")

    pairs_by_clip = {row["clip_id"]: row for row in pairs}
    candidate_counts: dict[str, int] = {}
    anomalies: list[Anomaly] = []
    seen_anomalies: set[tuple[str, tuple[str, ...]]] = set()

    def add_anomaly(clip_id: str, reasons: Sequence[str]) -> None:
        key = (clip_id, tuple(reasons))
        if key in seen_anomalies:
            return
        seen_anomalies.add(key)
        anomalies.append(Anomaly(clip_id=clip_id, reasons=tuple(reasons)))

    for row in pairs:
        if row["q_pair"] != "ok":
            reasons = row["reasons"] or [f"q_pair:{row['q_pair']}"]
            add_anomaly(row["clip_id"], reasons)

    evidence_dir = Path(out_dir) / "evidence"
    results: dict[str, GradeResult] = {}
    rank_items: list[RankItem] = []

    for candidate in candidates:
        candidate_counts[candidate.clip_id] = (
            candidate_counts.get(candidate.clip_id, 0) + 1
        )
        pair = pairs_by_clip.get(candidate.clip_id)
        if pair is None:
            add_anomaly(candidate.clip_id, ("candidate_without_pair",))
            continue
        if pair["q_pair"] == "reject":
            continue

        vi_image = cv2.imread(pair["vi_path"], cv2.IMREAD_UNCHANGED)
        ir_image = cv2.imread(pair["ir_path"], cv2.IMREAD_UNCHANGED)
        if vi_image is None or ir_image is None:
            add_anomaly(candidate.clip_id, ("image_missing",))
            continue
        try:
            crops = crop_candidate(
                candidate, vi_image=vi_image, ir_image=ir_image
            )
        except ValueError:
            add_anomaly(candidate.clip_id, ("crop_failed",))
            continue
        for crop in crops:
            save_crop(crop, evidence_dir)

        converted = to_grade_candidate(
            candidate,
            q_pair=pair["q_pair"],
            evidence_ids=tuple(crop.evidence_id for crop in crops),
        )
        result = grade(converted)
        if result is None:
            continue
        results[result.candidate_id] = result
        rank_items.append(
            RankItem(
                id=result.candidate_id,
                level=result.level,
                support=converted.support,
                box_area=candidate_box_area(candidate),
                ts=pair["ts"],
            )
        )

    ranked = rank(rank_items, budget=budget)
    alarms = tuple(
        to_alarm(results[item.id], rank=position)
        for position, item in enumerate(ranked.queue, start=1)
    )
    counts = {level: 0 for level in REPORT_LEVELS}
    for result in results.values():
        counts[result.level] += 1

    ok_clips = {row["clip_id"] for row in pairs if row["q_pair"] == "ok"}
    negative_evidence = sum(
        1 for clip_id in ok_clips if candidate_counts.get(clip_id, 0) == 0
    )
    data = ReportData(
        batch_id=batch_id or pairs_path.parent.name,
        alarms=alarms,
        anomalies=tuple(anomalies),
        manifest_ref=manifest_ref if manifest_ref is not None else read_manifest_ref(pairs_path),
        normal_count=counts["normal"],
        negative_evidence=negative_evidence,
        counts_override=counts,
        review_budget=budget,
        deferred_count=len(ranked.deferred),
        over_budget=ranked.over_budget,
        suggestion=ranked.suggestion,
    )
    bundle = render_report(data)
    json_path, md_path = write_report(bundle, Path(out_dir))
    message = (
        f"report: {len(alarms)} alarm(s), {len(anomalies)} anomaly(ies), "
        f"budget={budget} -> {json_path}"
    )
    return ReportOutcome(
        0, message, json_path=json_path, md_path=md_path, counts=counts
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nightlens.pipeline")
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--batch-id", default=None)
    parser.add_argument("--budget", type=int, default=20)
    args = parser.parse_args(argv)

    outcome = run_report(
        args.pairs,
        args.candidates,
        args.out,
        batch_id=args.batch_id,
        budget=args.budget,
    )
    print(outcome.message, file=sys.stderr)
    return outcome.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
