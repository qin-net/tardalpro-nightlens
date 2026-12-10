"""批处理 CLI：扫描 → 质检 →（可选）融合 → pairs.jsonl + manifest。

融合模型未就位时用 ``--scan-only`` 显式降级：仍产出配对与质检记录，
manifest 标 ``partial``，不假装融合成功。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from nightlens.checkpoint import ResumeLog
from nightlens.fuse import FusionUnavailable, make_backend
from nightlens.ingest import Pair, ScanResult, scan_pairs
from nightlens.manifest import (
    ALPHA,
    WeightRecord,
    append_run_manifest,
    build_manifest,
    collect_weights,
)
from nightlens.qc import QcThresholds, check_pair, qc_thresholds

FuseFn = Callable[[Path, Path], np.ndarray]


@dataclass(frozen=True)
class BatchOutcome:
    exit_code: int
    status: str
    message: str
    pairs_written: int = 0
    manifest_path: Path | None = None


def _default_run_id(batch_id: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{batch_id}-{stamp}"


def _write_fused(image: object, evidence_dir: Path) -> str:
    """按内容哈希写 PNG；相同内容重复运行不产生第二份证据。"""
    if not isinstance(image, np.ndarray) or image.size == 0:
        raise ValueError("fusion produced an empty image")
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("fusion image could not be encoded as PNG")

    payload = encoded.tobytes()
    evidence_id = "E" + hashlib.sha256(payload).hexdigest()[:16]
    evidence_dir.mkdir(parents=True, exist_ok=True)
    target = evidence_dir / f"{evidence_id}.png"
    if target.is_file():
        return evidence_id

    descriptor, temp_name = tempfile.mkstemp(
        dir=evidence_dir, prefix=".evidence.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    finally:
        Path(temp_name).unlink(missing_ok=True)
    return evidence_id


def _anomaly_payload(scan: ScanResult) -> list[dict[str, Any]]:
    return [
        {
            "clip_id": rejected.clip_id,
            "reasons": list(rejected.reasons),
            "paths": [str(path) for path in rejected.paths],
        }
        for rejected in scan.rejected
    ]


def _pair_record(pair: Pair, *, thresholds: QcThresholds | None) -> dict[str, Any]:
    quality = check_pair(pair.ir_path, pair.vi_path, thresholds)
    return {
        "clip_id": pair.clip_id,
        "camera_id": pair.camera_id,
        "ts": pair.ts,
        "ir_path": str(pair.ir_path),
        "vi_path": str(pair.vi_path),
        "q_pair": quality.q_pair,
        "metrics": quality.metrics,
        "reasons": list(quality.reasons),
        "fused": False,
        "evidence_id": None,
        "fusion": None,
    }


def run_batch(
    input_dir: Path,
    out_dir: Path,
    *,
    weights_dir: Path | None = None,
    fuse: FuseFn | None = None,
    backend: str = "classical",
    device: str = "cpu",
    thresholds: QcThresholds | None = None,
    qc_profile: str = "default",
    scan_only: bool = False,
    resume: bool = True,
    run_id: str | None = None,
    tool_ver: str = "",
    alpha: float = ALPHA,
) -> BatchOutcome:
    started = time.perf_counter()
    if thresholds is None:
        thresholds = qc_thresholds(qc_profile)
        qc_profile_name = qc_profile
    else:
        qc_profile_name = "custom"
    scan = scan_pairs(input_dir)
    if not scan.pairs:
        return BatchOutcome(2, "empty", "未找到可配对文件")

    weights: tuple[WeightRecord, ...] = ()
    if weights_dir is not None:
        weights = collect_weights(weights_dir)
    fusion_name = "none"
    if not scan_only:
        if fuse is not None:
            # 兼容显式注入的融合函数：沿用「必须有权重」的旧契约。
            missing = [
                record.name for record in weights if record.status != "present"
            ]
            if not weights or missing:
                detail = ", ".join(missing) if missing else "fuse() 未就位"
                return BatchOutcome(
                    3, "model_unavailable", f"model_unavailable: {detail}"
                )
            fusion_name = "injected"
        else:
            try:
                selected = make_backend(
                    backend, weights_dir=weights_dir, device=device
                )
            except FusionUnavailable as exc:
                return BatchOutcome(
                    3, "model_unavailable", f"model_unavailable: {exc}"
                )
            if not selected.available:
                reason = getattr(
                    selected,
                    "unavailable_reason",
                    f"{selected.name} backend not available",
                )
                return BatchOutcome(
                    3, "model_unavailable", f"model_unavailable: {reason}"
                )
            if selected.name == "tardal":
                missing = [
                    record.name for record in weights if record.status != "present"
                ]
                if not weights or missing:
                    detail = ", ".join(missing) if missing else "weights 未就位"
                    return BatchOutcome(
                        3, "model_unavailable", f"model_unavailable: {detail}"
                    )
            fuse = selected.fuse
            fusion_name = selected.name

    pairs_path = out_dir / "pairs.jsonl"
    if not resume:
        pairs_path.unlink(missing_ok=True)
    log = ResumeLog(pairs_path, key="clip_id")

    counts = {"pairs": 0, "ok": 0, "degraded": 0, "reject": 0, "skipped": 0}
    fusion_failed = False
    written = 0
    total = len(scan.pairs)

    for index, pair in enumerate(scan.pairs, start=1):
        if log.is_done(pair.clip_id):
            counts["skipped"] += 1
            continue

        record = _pair_record(pair, thresholds=thresholds)
        counts["pairs"] += 1
        counts[record["q_pair"]] += 1

        if not scan_only and record["q_pair"] != "reject" and fuse is not None:
            try:
                record["evidence_id"] = _write_fused(
                    fuse(pair.ir_path, pair.vi_path), out_dir / "evidence"
                )
                record["fused"] = True
                record["fusion"] = fusion_name
            except Exception as exc:  # noqa: BLE001 — 单组融合失败不中断整批
                record["fusion_error"] = type(exc).__name__
                fusion_failed = True

        log.append(record)
        written += 1
        if index % 10 == 0:
            print(f"[{index}/{total}] {pair.clip_id}", file=sys.stderr)

    partial = (
        scan_only
        or fusion_failed
        or bool(scan.rejected)
        or counts["reject"] > 0
    )
    status = "partial" if partial else "done"
    manifest = build_manifest(
        run_id=run_id or _default_run_id(input_dir.name),
        batch_id=input_dir.name,
        weights=weights,
        alpha=alpha,
        fusion=fusion_name,
        qc_profile=qc_profile_name,
        status=status,
        tool_ver=tool_ver,
        duration_s=round(time.perf_counter() - started, 4),
        machine=platform.node() or None,
    )
    payload: dict[str, Any] = manifest.to_dict()
    payload["mode"] = "scan_only" if scan_only else "full"
    payload["counts"] = counts
    payload["anomalies"] = _anomaly_payload(scan)
    manifest_path = append_run_manifest(out_dir / "manifest.json", payload)

    exit_code = 1 if partial else 0
    return BatchOutcome(
        exit_code,
        status,
        f"{status}: {written} pair(s) written, {counts['skipped']} resumed",
        pairs_written=written,
        manifest_path=manifest_path,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nightlens.batch")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--weights", type=Path, default=None)
    parser.add_argument(
        "--backend",
        choices=("classical", "tardal"),
        default="classical",
        help="融合后端；tardal 需本地权重与 torch，缺失时显式退出 3",
    )
    parser.add_argument(
        "--device",
        choices=("cpu", "cuda"),
        default="cpu",
        help="TarDAL 推理设备；cuda 需本机 CUDA，缺失时显式退出 3",
    )
    parser.add_argument("--scan-only", action="store_true")
    parser.add_argument(
        "--qc-profile",
        choices=("default", "night"),
        default="default",
        help="质检阈值档位；night 放宽夜间可见光亮度与跨模态相位峰",
    )
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--alpha", type=float, default=ALPHA)
    parser.add_argument("--tool-ver", default="")
    args = parser.parse_args(argv)

    outcome = run_batch(
        args.input,
        args.out,
        weights_dir=args.weights,
        backend=args.backend,
        device=args.device,
        scan_only=args.scan_only,
        qc_profile=args.qc_profile,
        resume=not args.no_resume,
        alpha=args.alpha,
        tool_ver=args.tool_ver,
    )
    if outcome.message:
        print(outcome.message, file=sys.stderr)
    return outcome.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
