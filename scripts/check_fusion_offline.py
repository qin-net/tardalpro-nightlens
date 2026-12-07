"""门禁：不联网、不加载模型，跑一次经典融合并确认输出可复现。"""

from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nightlens.fuse import ClassicalFusion


def main() -> int:
    rng = np.random.default_rng(11)
    ir = rng.integers(0, 256, size=(64, 64), dtype=np.uint8)
    vi = rng.integers(0, 256, size=(64, 64, 3), dtype=np.uint8)

    with tempfile.TemporaryDirectory(prefix="nightlens-fusion-") as raw:
        directory = Path(raw)
        ir_path = directory / "ir.png"
        vi_path = directory / "vi.png"
        cv2.imwrite(str(ir_path), ir)
        cv2.imwrite(str(vi_path), vi)

        backend = ClassicalFusion()
        first = backend.fuse(ir_path, vi_path)
        second = backend.fuse(ir_path, vi_path)

    if first.shape != (64, 64, 3) or first.dtype != np.uint8:
        print(f"fusion output shape/dtype unexpected: {first.shape} {first.dtype}")
        return 1
    if not np.array_equal(first, second):
        print("fusion is not deterministic across two runs")
        return 1

    digest = hashlib.sha256(first.tobytes()).hexdigest()[:16]
    print(f"{backend.name} offline ok: {first.shape} sha256:{digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
