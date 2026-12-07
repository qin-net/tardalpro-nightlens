"""002 任务 9：把 001 的 ``pairs.jsonl`` 装配成候选表。

检测后端可注入以验证装配逻辑；默认 YOLOX 尚未接入，CLI 显式退出 3，
不会把测试替身的框写成生产候选。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nightlens.associate import (
    AssociateConfig,
    Box,
    Candidate,
    Source,
    associate,
)
from nightlens.calibration import load_calibration
from nightlens.detect import Detector, DetectorUnavailable, detect, make_detector

CANDIDATES_FILENAME = "candidates.jsonl"


@dataclass
class CandidateBuild:
    candidates: list[Candidate]
    skipped: list[dict[str, Any]]
    source_errors: dict[str, int]
    calibrated: bool
    pairs_seen: int


@dataclass(frozen=True)
class CandidateOutcome:
    exit_code: int
    message: str
    path: Path | None = None
    build: CandidateBuild | None = None


def _row(line: str, number: int) -> dict[str, Any]:
    try:
        payload = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid pairs JSON at line {number}") from exc
    if not isinstance(payload, dict):
        raise ValueError(  # noqa: TRY004 — JSON 行类型不对属于输入错误
            f"pairs row {number} must be a JSON object"
        )
    for key in ("clip_id", "q_pair", "vi_path", "ir_path"):
        value = payload.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"pairs row {number} has invalid {key!r}")
    evidence_id = payload.get("evidence_id")
    if evidence_id is not None and not isinstance(evidence_id, str):
        raise ValueError(f"pairs row {number} has invalid 'evidence_id'")
    return payload


def _candidate_payload(candidate: Candidate) -> dict[str, Any]:
    return {
        "id": candidate.id,
        "clip_id": candidate.clip_id,
        "support": {
            source: {
                "box": list(hit.box),
                "score": hit.score,
                "cls": hit.cls,
            }
            for source, hit in candidate.support.items()
        },
        "derived": dict(candidate.derived),
        "n_independent": candidate.n_independent,
        "thr_used": dict(candidate.thr_used),
        "calibrated": candidate.calibrated,
    }


def build_candidates(
    pairs_path: Path,
    *,
    detector: Detector,
    config: AssociateConfig | None = None,
) -> CandidateBuild:
    """逐对跑 VI/IR/融合检测并关联；派生视图不独立成候选。"""
    if not detector.available:
        reason = getattr(
            detector, "unavailable_reason", f"{detector.name} backend not available"
        )
        raise DetectorUnavailable(reason)

    cfg = config or AssociateConfig(calibrated=False)
    evidence_dir = Path(pairs_path).parent / "evidence"
    candidates: list[Candidate] = []
    skipped: list[dict[str, Any]] = []
    source_errors: dict[str, int] = {}
    pairs_seen = 0

    for number, raw in enumerate(
        Path(pairs_path).read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not raw.strip():
            continue
        row = _row(raw, number)
        pairs_seen += 1
        clip_id = row["clip_id"]
        if row["q_pair"] == "reject":
            skipped.append({"clip_id": clip_id, "reason": "q_pair_reject"})
            continue

        evidence_id = row.get("evidence_id")
        fused_path = (
            evidence_dir / f"{evidence_id}.png"
            if evidence_id and (evidence_dir / f"{evidence_id}.png").is_file()
            else None
        )
        sources: list[tuple[Source, Path, float]] = [
            ("vi", Path(row["vi_path"]), cfg.vi_thr),
            ("ir", Path(row["ir_path"]), cfg.ir_thr),
        ]
        if fused_path is not None:
            sources.append(("fused", fused_path, cfg.vi_thr))

        boxes: dict[str, list[Box]] = {"vi": [], "ir": [], "fused": []}
        for source, image_path, thr in sources:
            try:
                boxes[source] = detect(
                    image_path, source, thr, detector=detector
                )
            except Exception:  # noqa: BLE001 — 单路失败降级，不中断整批
                source_errors[source] = source_errors.get(source, 0) + 1
                skipped.append(
                    {"clip_id": clip_id, "reason": f"source_error:{source}"}
                )

        candidates.extend(
            associate(
                boxes["vi"],
                boxes["ir"],
                boxes["fused"],
                clip_id=clip_id,
                config=cfg,
            )
        )

    return CandidateBuild(
        candidates=candidates,
        skipped=skipped,
        source_errors=source_errors,
        calibrated=cfg.calibrated,
        pairs_seen=pairs_seen,
    )


def _write_candidates(path: Path, candidates: Sequence[Candidate]) -> Path:
    payload = "".join(
        json.dumps(_candidate_payload(candidate), ensure_ascii=False) + "\n"
        for candidate in candidates
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        dir=path.parent, prefix=".candidates.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        Path(temp_name).unlink(missing_ok=True)
    return path


def run_candidates(
    pairs_path: Path,
    out_dir: Path,
    *,
    detector: Detector | None = None,
    calibration_path: Path | None = None,
    config: AssociateConfig | None = None,
    weights_path: Path | None = None,
    device: str | None = None,
) -> CandidateOutcome:
    if not Path(pairs_path).is_file():
        return CandidateOutcome(2, "未找到 pairs.jsonl")

    selected = detector or make_detector(weights=weights_path, device=device)
    if not selected.available:
        reason = getattr(
            selected,
            "unavailable_reason",
            f"{selected.name} backend not available",
        )
        return CandidateOutcome(
            3, f"detector_unavailable: {reason}"
        )

    cfg = config or load_calibration(calibration_path)
    try:
        build = build_candidates(pairs_path, detector=selected, config=cfg)
    except DetectorUnavailable as exc:
        return CandidateOutcome(3, f"detector_unavailable: {exc}")
    except ValueError as exc:
        return CandidateOutcome(1, f"invalid_input: {exc}")

    path = _write_candidates(Path(out_dir) / CANDIDATES_FILENAME, build.candidates)
    return CandidateOutcome(
        0,
        (
            f"done: {len(build.candidates)} candidate(s) from "
            f"{build.pairs_seen} pair(s)"
        ),
        path=path,
        build=build,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nightlens.candidates")
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, default=None)
    parser.add_argument(
        "--weights",
        type=Path,
        default=None,
        help="YOLOX 权重路径；默认 weights/v1/yolox_s.pth（离线提供）",
    )
    parser.add_argument(
        "--device",
        choices=("cpu", "cuda"),
        default=None,
        help="推理设备；默认有 CUDA 用 CUDA，否则 CPU",
    )
    parser.add_argument(
        "--detector",
        choices=("yolox",),
        default="yolox",
        help="检测后端；YOLOX 权重或运行时缺失时退出 3",
    )
    args = parser.parse_args(argv)

    outcome = run_candidates(
        args.pairs,
        args.out,
        calibration_path=args.calibration,
        weights_path=args.weights,
        device=args.device,
    )
    print(outcome.message, file=sys.stderr)
    return outcome.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
