"""门禁：不联网，加载本地 TarDAL-DT 权重，跑两次并确认输出一致。"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nightlens.fuse import TarDALFusion


def main() -> int:
    weight = ROOT / "weights" / "v1" / "tardal-dt.pth"
    if not weight.is_file():
        print(f"tardal model-load SKIP: missing {weight}")
        return 0
    if importlib.util.find_spec("torch") is None:
        print("tardal model-load SKIP: torch is not installed")
        return 0

    rng = np.random.default_rng(13)
    ir = rng.integers(0, 256, size=(64, 64), dtype=np.uint8)
    vi = rng.integers(0, 256, size=(64, 64, 3), dtype=np.uint8)

    with tempfile.TemporaryDirectory(prefix="nightlens-tardal-") as raw:
        directory = Path(raw)
        ir_path = directory / "ir.png"
        vi_path = directory / "vi.png"
        cv2.imwrite(str(ir_path), ir)
        cv2.imwrite(str(vi_path), vi)

        backend = TarDALFusion(weight.parent)
        if not backend.available:
            print(f"tardal model-load FAILED: {backend.unavailable_reason}")
            return 1
        started = time.perf_counter()
        first = backend.fuse(ir_path, vi_path)
        elapsed = time.perf_counter() - started
        second = backend.fuse(ir_path, vi_path)

    if first.shape != (64, 64, 3) or first.dtype != np.uint8:
        print(f"fusion output shape/dtype unexpected: {first.shape} {first.dtype}")
        return 1
    if not np.array_equal(first, second):
        print("fusion is not deterministic across two runs")
        return 1

    digest = hashlib.sha256(first.tobytes()).hexdigest()[:16]
    print(
        f"{backend.name} model-load ok: {first.shape} "
        f"cpu {elapsed * 1000:.0f} ms sha256:{digest}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
