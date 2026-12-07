"""把离线批处理产物登记进 SQLite，供 005 Web 工作台读取。

只认已生成的候选与证据文件；不重新推理、不下载、不覆盖已有批次。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2

from nightlens.associate import Candidate
from nightlens.crop import crop_candidate
from nightlens.pipeline import candidate_box_area, load_candidates, load_pairs, read_manifest_ref
from nightlens.report import Anomaly
from nightlens.store import BatchExists, BatchStore, CandidateRecord


@dataclass(frozen=True)
class ImportOutcome:
    exit_code: int
    message: str
    batch_id: str | None = None
    candidates: int = 0
    counts: dict[str, int] | None = None


def _support_meta(candidate: Candidate) -> dict[str, dict[str, Any]]:
    return {
        source: {
            "box": list(hit.box),
            "score": hit.score,
            "cls": hit.cls,
        }
        for source, hit in candidate.support.items()
    }


def _anomalies(pairs: list[dict[str, Any]], orphan_clips: set[str]) -> tuple[Anomaly, ...]:
    anomalies: list[Anomaly] = []
    seen: set[tuple[str, tuple[str, ...]]] = set()
    for row in pairs:
        if row["q_pair"] == "ok":
            continue
        reasons = tuple(row["reasons"] or [f"q_pair:{row['q_pair']}"])
        key = (row["clip_id"], reasons)
        if key not in seen:
            seen.add(key)
            anomalies.append(Anomaly(clip_id=row["clip_id"], reasons=reasons))
    for clip_id in sorted(orphan_clips):
        key = (clip_id, ("candidate_without_pair",))
        if key not in seen:
            seen.add(key)
            anomalies.append(
                Anomaly(clip_id=clip_id, reasons=("candidate_without_pair",))
            )
    return tuple(anomalies)


def import_batch(
    pairs_path: Path,
    candidates_path: Path,
    evidence_dir: Path,
    state_path: Path,
    *,
    batch_id: str | None = None,
    budget: int = 20,
) -> ImportOutcome:
    pairs_path = Path(pairs_path)
    candidates_path = Path(candidates_path)
    evidence_dir = Path(evidence_dir)
    if not pairs_path.is_file():
        return ImportOutcome(2, f"未找到 pairs.jsonl: {pairs_path}")
    if not candidates_path.is_file():
        return ImportOutcome(2, f"未找到 candidates.jsonl: {candidates_path}")
    if not evidence_dir.is_dir():
        return ImportOutcome(2, f"未找到证据目录: {evidence_dir}")

    selected_id = batch_id or pairs_path.parent.name
    store = BatchStore(state_path)
    if store.batch_exists(selected_id):
        return ImportOutcome(1, f"batch_exists: {selected_id}", batch_id=selected_id)

    try:
        pairs = load_pairs(pairs_path)
        candidates = load_candidates(candidates_path)
    except ValueError as exc:
        return ImportOutcome(1, f"invalid_input: {exc}", batch_id=selected_id)

    pairs_by_clip = {row["clip_id"]: row for row in pairs}
    records: list[CandidateRecord] = []
    orphan_clips: set[str] = set()

    for candidate in candidates:
        pair = pairs_by_clip.get(candidate.clip_id)
        if pair is None:
            orphan_clips.add(candidate.clip_id)
            continue
        if pair["q_pair"] == "reject":
            continue

        vi_image = cv2.imread(pair["vi_path"], cv2.IMREAD_UNCHANGED)
        ir_image = cv2.imread(pair["ir_path"], cv2.IMREAD_UNCHANGED)
        if vi_image is None or ir_image is None:
            return ImportOutcome(
                1, f"image_missing: {candidate.clip_id}", batch_id=selected_id
            )
        try:
            crops = crop_candidate(candidate, vi_image=vi_image, ir_image=ir_image)
        except ValueError:
            return ImportOutcome(
                1, f"crop_failed: {candidate.clip_id}", batch_id=selected_id
            )

        missing = [
            crop.evidence_id
            for crop in crops
            if not (evidence_dir / f"{crop.evidence_id}.png").is_file()
        ]
        if missing:
            return ImportOutcome(
                1,
                (
                    f"evidence_missing: {len(missing)} file(s) under {evidence_dir}"
                    f" (first={missing[0]})"
                ),
                batch_id=selected_id,
            )

        records.append(
            CandidateRecord(
                id=candidate.id,
                support=tuple(source for source in ("vi", "ir") if source in candidate.support),
                q_pair=pair["q_pair"],
                derived_fused=bool(candidate.derived.get("fused", False)),
                n_independent=candidate.n_independent,
                vlm="not_run",
                evidence_ids=tuple(crop.evidence_id for crop in crops),
                box_area=candidate_box_area(candidate),
                ts=pair["ts"],
                evidence_meta={crop.source: crop.evidence_id for crop in crops},
                support_meta=_support_meta(candidate),
            )
        )

    try:
        store.create_batch(
            selected_id,
            records,
            anomalies=_anomalies(pairs, orphan_clips),
            manifest_ref=read_manifest_ref(pairs_path),
        )
    except BatchExists as exc:
        return ImportOutcome(1, f"batch_exists: {exc}", batch_id=selected_id)
    except ValueError as exc:
        return ImportOutcome(1, f"invalid_input: {exc}", batch_id=selected_id)

    summary = store.grade(selected_id, budget=budget)
    return ImportOutcome(
        0,
        f"imported: {selected_id} ({len(records)} candidate(s)) -> {state_path}",
        batch_id=selected_id,
        candidates=len(records),
        counts=summary.counts,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nightlens.import_batch")
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--batch-id", default=None)
    parser.add_argument("--budget", type=int, default=20)
    args = parser.parse_args(argv)

    outcome = import_batch(
        args.pairs,
        args.candidates,
        args.evidence_dir,
        args.state,
        batch_id=args.batch_id,
        budget=args.budget,
    )
    print(outcome.message, file=sys.stderr)
    return outcome.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
