"""目录扫描与 IR/VI 配对。

文件名规则：``<camera>_<timestamp>_<ir|vi>.<ext>``

- camera 允许包含下划线，所以从右侧切分；
- 扩展名大小写不敏感；
- 缺一路、同侧重复、扩展名不支持、命名不合法都进 ``rejected``，不中断整批。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ALLOWED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".bmp"})
KINDS = frozenset({"ir", "vi"})
MAX_FILE_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class Pair:
    clip_id: str
    camera_id: str
    ts: str
    ir_path: Path
    vi_path: Path


@dataclass(frozen=True)
class Rejected:
    clip_id: str | None
    camera_id: str | None
    ts: str | None
    paths: tuple[Path, ...]
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class ScanResult:
    pairs: tuple[Pair, ...]
    rejected: tuple[Rejected, ...]


def _parse(path: Path) -> tuple[str, str, str] | None:
    parts = path.stem.rsplit("_", 2)
    if len(parts) != 3:
        return None
    camera, ts, kind = parts
    if not camera or not ts or kind not in KINDS:
        return None
    return camera, ts, kind


def scan_pairs(input_dir: Path, *, max_bytes: int = MAX_FILE_BYTES) -> ScanResult:
    """扫描目录，返回可用配对与带原因码的拒绝项。"""
    if not input_dir.is_dir():
        raise NotADirectoryError(input_dir)

    groups: dict[tuple[str, str], dict[str, list[Path]]] = {}
    oversized: dict[tuple[str, str], list[Path]] = {}
    rejected: list[Rejected] = []

    for path in sorted(input_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file() or path.name.startswith("."):
            continue

        parsed = _parse(path)
        if parsed is None:
            rejected.append(Rejected(None, None, None, (path,), ("unrecognized_name",)))
            continue

        camera, ts, kind = parsed
        clip_id = f"{camera}_{ts}"
        if path.suffix.lower() not in ALLOWED_EXTENSIONS:
            rejected.append(
                Rejected(clip_id, camera, ts, (path,), ("unsupported_extension",))
            )
            continue

        groups.setdefault((camera, ts), {"ir": [], "vi": []})[kind].append(path)
        if path.stat().st_size > max_bytes:
            oversized.setdefault((camera, ts), []).append(path)

    pairs: list[Pair] = []
    for camera, ts in sorted(groups):
        irs = sorted(groups[(camera, ts)]["ir"])
        vis = sorted(groups[(camera, ts)]["vi"])
        clip_id = f"{camera}_{ts}"

        too_large = oversized.get((camera, ts))
        if too_large:
            rejected.append(
                Rejected(
                    clip_id,
                    camera,
                    ts,
                    tuple(sorted(too_large)),
                    ("file_too_large",),
                )
            )
            continue

        reasons: list[str] = []
        offending: list[Path] = []
        if not irs:
            reasons.append("missing_ir")
            offending.extend(vis)
        if not vis:
            reasons.append("missing_vi")
            offending.extend(irs)
        if len(irs) > 1:
            reasons.append("duplicate_ir")
            offending.extend(irs)
        if len(vis) > 1:
            reasons.append("duplicate_vi")
            offending.extend(vis)

        if reasons:
            rejected.append(
                Rejected(clip_id, camera, ts, tuple(sorted(set(offending))), tuple(reasons))
            )
            continue

        pairs.append(Pair(clip_id, camera, ts, irs[0], vis[0]))

    rejected.sort(key=lambda item: (item.clip_id or "", item.paths[0].name, item.reasons))
    return ScanResult(pairs=tuple(pairs), rejected=tuple(rejected))
