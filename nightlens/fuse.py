"""融合后端：默认经典 Laplacian 金字塔，TarDAL 保留为正式算法入口。

P0 先保证链路可跑：经典方法不依赖 torch/GPU/权重，现场断网也能出图。
正式算法接入时只需实现 ``TarDALFusion``（或新增同协议后端），batch 与
manifest 的选择逻辑不变；``fusion`` 字段会记录实际使用的方法。
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from nightlens.manifest import ALPHA


class FusionUnavailable(RuntimeError):
    """请求的融合后端不可用；消息应能直接展示给操作员。"""


class FusionBackend(Protocol):
    name: str
    available: bool

    def fuse(self, ir_path: Path, vi_path: Path) -> np.ndarray: ...


def _read_color(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"cannot read image: {path}")
    return image


def _laplacian_pyramid(image: np.ndarray, levels: int) -> list[np.ndarray]:
    gaussian = [image]
    for _ in range(levels - 1):
        gaussian.append(cv2.pyrDown(gaussian[-1]))

    pyramid = [gaussian[-1]]
    for index in range(len(gaussian) - 1, 0, -1):
        finer = gaussian[index - 1]
        up = cv2.pyrUp(
            gaussian[index], dstsize=(finer.shape[1], finer.shape[0])
        )
        pyramid.append(finer - up)
    return pyramid


class ClassicalFusion:
    """可见光与红外的 Laplacian 金字塔融合，确定性、无外部权重。"""

    name = "classical-laplacian"
    available = True

    def __init__(self, alpha: float = ALPHA, *, levels: int | None = None) -> None:
        if not 0.0 <= alpha <= 1.0:
            raise ValueError(f"alpha must be within [0, 1], got {alpha}")
        if levels is not None and levels < 1:
            raise ValueError(f"levels must be >= 1, got {levels}")
        self.alpha = alpha
        self.levels = levels

    def _level_count(self, height: int, width: int) -> int:
        if self.levels is not None:
            return self.levels
        # 每层减半，最多 4 层；小图也至少保留顶层。
        return max(1, min(4, int(np.log2(max(1, min(height, width))))))

    def fuse(self, ir_path: Path, vi_path: Path) -> np.ndarray:
        ir = _read_color(ir_path)
        vi = _read_color(vi_path)
        if ir.shape[:2] != vi.shape[:2]:
            ir = cv2.resize(
                ir, (vi.shape[1], vi.shape[0]), interpolation=cv2.INTER_AREA
            )

        ir_f = ir.astype(np.float32)
        vi_f = vi.astype(np.float32)
        levels = self._level_count(vi.shape[0], vi.shape[1])
        ir_pyramid = _laplacian_pyramid(ir_f, levels)
        vi_pyramid = _laplacian_pyramid(vi_f, levels)

        # 顶层按 alpha 偏向可见光；细节层逐像素取绝对值更大的系数。
        fused = [self.alpha * vi_pyramid[0] + (1.0 - self.alpha) * ir_pyramid[0]]
        for ir_detail, vi_detail in zip(ir_pyramid[1:], vi_pyramid[1:]):
            fused.append(
                np.where(
                    np.abs(ir_detail) >= np.abs(vi_detail),
                    ir_detail,
                    vi_detail,
                )
            )

        current = fused[0]
        for detail in fused[1:]:
            up = cv2.pyrUp(
                current, dstsize=(detail.shape[1], detail.shape[0])
            )
            current = up + detail

        return np.clip(np.rint(current), 0, 255).astype(np.uint8)


class TarDALFusion:
    """正式算法入口：接口与经典后端一致，尚未接入运行时与权重。"""

    name = "tardal"
    available = False
    unavailable_reason = (
        "TarDAL backend is an entry point only; runtime/weights are not wired. "
        "Use --backend classical until S-001 lands."
    )

    def __init__(self, weights_dir: Path | None = None) -> None:
        self.weights_dir = weights_dir

    def fuse(self, ir_path: Path, vi_path: Path) -> np.ndarray:
        raise FusionUnavailable(self.unavailable_reason)


def make_backend(
    name: str, *, weights_dir: Path | None = None
) -> FusionBackend:
    if name == "classical":
        return ClassicalFusion()
    if name == "tardal":
        return TarDALFusion(weights_dir)
    raise FusionUnavailable(f"unknown fusion backend: {name!r}")
