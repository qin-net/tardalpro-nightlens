"""run_manifest：权重哈希、融合 alpha 与状态固化。

权重只读本地目录；缺失记录为 ``missing``（D-002，禁止运行时下载），
绝不在这里发起网络请求。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nightlens.checkpoint import write_json_atomic

SCHEMA_VERSION = 1
ALPHA = 0.8
DEFAULT_WEIGHTS = ("tardal-dt.pth", "mask-u2.pth")
STATUSES = frozenset({"done", "partial", "failed"})
_CHUNK_BYTES = 1024 * 1024


@dataclass(frozen=True)
class WeightRecord:
    name: str
    sha256: str | None
    size_bytes: int
    status: str


@dataclass(frozen=True)
class Manifest:
    run_id: str
    batch_id: str
    weights: tuple[WeightRecord, ...]
    alpha: float = ALPHA
    fusion: str = "unspecified"
    qc_profile: str = "default"
    status: str = "done"
    nondeterministic: bool = False
    tool_ver: str = ""
    created_at: str = ""
    duration_s: float | None = None
    machine: str | None = None
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "batch_id": self.batch_id,
            "tool_ver": self.tool_ver,
            "alpha": self.alpha,
            "fusion": self.fusion,
            "qc_profile": self.qc_profile,
            "status": self.status,
            "nondeterministic": self.nondeterministic,
            "created_at": self.created_at,
            "duration_s": self.duration_s,
            "machine": self.machine,
            "weights": [
                {
                    "name": record.name,
                    "sha256": record.sha256,
                    "size_bytes": record.size_bytes,
                    "status": record.status,
                }
                for record in self.weights
            ],
        }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_weights(
    directory: Path, *, names: Sequence[str] = DEFAULT_WEIGHTS
) -> tuple[WeightRecord, ...]:
    """按固定顺序读取本地权重；缺失项保留占位，不中断整批。"""
    records: list[WeightRecord] = []
    for name in names:
        path = directory / name
        if not path.is_file():
            records.append(WeightRecord(name, None, 0, "missing"))
            continue
        records.append(
            WeightRecord(name, sha256_file(path), path.stat().st_size, "present")
        )
    return tuple(records)


def build_manifest(
    *,
    run_id: str,
    batch_id: str,
    weights: Sequence[WeightRecord],
    alpha: float = ALPHA,
    fusion: str = "unspecified",
    qc_profile: str = "default",
    status: str = "done",
    nondeterministic: bool = False,
    tool_ver: str = "",
    created_at: str | None = None,
    duration_s: float | None = None,
    machine: str | None = None,
) -> Manifest:
    if not run_id:
        raise ValueError("run_id must not be empty")
    if status not in STATUSES:
        raise ValueError(f"unknown status: {status}")
    if not 0.0 <= alpha <= 1.0:
        raise ValueError(f"alpha must be within [0, 1], got {alpha}")
    if not fusion:
        raise ValueError("fusion method must not be empty")
    if not qc_profile:
        raise ValueError("qc profile must not be empty")

    records = tuple(weights)
    if status == "done" and any(record.status != "present" for record in records):
        status = "partial"

    return Manifest(
        run_id=run_id,
        batch_id=batch_id,
        weights=records,
        alpha=alpha,
        fusion=fusion,
        qc_profile=qc_profile,
        status=status,
        nondeterministic=nondeterministic,
        tool_ver=tool_ver,
        created_at=created_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        duration_s=duration_s,
        machine=machine,
    )


def write_manifest(path: Path, manifest: Manifest) -> Path:
    """原子写入；中途失败不会留下半个 manifest。"""
    write_json_atomic(path, manifest.to_dict())
    return path


def append_run_manifest(path: Path, run: Mapping[str, Any]) -> Path:
    """同一目录重复运行：追加 run，不覆盖旧 run；坏文件报错而不是静默重写。"""
    runs: list[Any] = []
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("runs"), list):
            raise ValueError(f"{path}: expected a manifest with a runs list")
        runs = list(payload["runs"])
    runs.append(dict(run))
    write_json_atomic(path, {"schema_version": SCHEMA_VERSION, "runs": runs})
    return path
