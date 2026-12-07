"""检测后端协议与单图推理封装。

YOLOX 权重与运行时尚未接入（S-001）；默认后端显式返回 ``DetectorUnavailable``，
不做「用别的模型凑一个」的静默替换。测试通过注入 ``Detector`` 验证路由与确定性。
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from nightlens.associate import Box, Source
from nightlens.preprocess import load_ir


class DetectorUnavailable(RuntimeError):
    """检测后端不可用：未接入运行时、缺权重或后端名未知。"""


class Detector(Protocol):
    name: str
    available: bool

    def detect(self, image_path: Path, source: Source, thr: float) -> list[Box]: ...


class YoloXDetector:
    """正式检测入口占位：接口与许可已定，权重/推理未接入。"""

    name = "yolox"
    available = False

    unavailable_reason = (
        "YOLOX detector is an entry point only; weights and runtime are not wired. "
        "See 002 task 6 and S-001."
    )

    def detect(self, image_path: Path, source: Source, thr: float) -> list[Box]:
        raise DetectorUnavailable(self.unavailable_reason)


def make_detector(name: str = "yolox") -> Detector:
    """按名称选择检测后端；未知名称明确失败，不回退到其他模型。"""
    if name == "yolox":
        return YoloXDetector()
    raise DetectorUnavailable(f"unknown detector backend: {name!r}")


def load_for_detection(image_path: Path, source: Source) -> np.ndarray:
    """按源读取图像：IR 走固定复制预处理，VI/融合保持三通道。"""
    if source == "ir":
        return load_ir(image_path)
    image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(f"cannot read image: {image_path}")
    return image


def detect(
    image_path: Path,
    source: Source,
    thr: float,
    *,
    detector: Detector | None = None,
) -> list[Box]:
    """单图检测入口；``detector`` 仅用于测试或显式注入后端。"""
    if source not in ("vi", "ir", "fused"):
        raise ValueError(f"unknown detection source: {source!r}")
    if not 0.0 <= thr <= 1.0:
        raise ValueError(f"threshold must be within [0, 1]: {thr!r}")

    backend = detector or make_detector()
    if not backend.available:
        reason = getattr(
            backend,
            "unavailable_reason",
            f"{backend.name} backend not available",
        )
        raise DetectorUnavailable(reason)
    return backend.detect(Path(image_path), source, thr)
