"""图像对质检：尺寸一致、亮度均值、Laplacian 方差、相位相关配准。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

QPair = Literal["ok", "degraded", "reject"]


@dataclass(frozen=True)
class QcThresholds:
    min_brightness: float = 20.0
    min_brightness_vi: float | None = None
    min_sharpness: float = 30.0
    min_sharpness_vi: float | None = None
    min_phase_peak: float = 0.2
    max_shift_px: float = 8.0

    @classmethod
    def night(cls) -> QcThresholds:
        """夜间场景：可见光本来就暗，跨模态相位峰不可靠。

        只拦住 IR 过暗、整体糊、明显大位移；不把「夜间低照度」当缺陷。
        """
        return cls(
            min_brightness=20.0,
            min_brightness_vi=1.0,
            min_sharpness=5.0,
            min_sharpness_vi=5.0,
            min_phase_peak=0.0,
            max_shift_px=64.0,
        )


def qc_thresholds(profile: str) -> QcThresholds:
    if profile == "default":
        return QcThresholds()
    if profile == "night":
        return QcThresholds.night()
    raise ValueError(f"unknown qc profile: {profile!r}")


@dataclass(frozen=True)
class QcResult:
    q_pair: QPair
    metrics: dict[str, float]
    reasons: tuple[str, ...]


def _read(path: Path) -> np.ndarray | None:
    return cv2.imread(str(path), cv2.IMREAD_UNCHANGED)


def to_gray(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image
    if image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def brightness_mean(image: np.ndarray) -> float:
    return float(np.mean(to_gray(image)))


def laplacian_variance(image: np.ndarray) -> float:
    return float(cv2.Laplacian(to_gray(image), cv2.CV_64F).var())


def phase_correlation(
    ir_gray: np.ndarray, vi_gray: np.ndarray
) -> tuple[float, float, float]:
    if ir_gray.shape != vi_gray.shape:
        raise ValueError("phase_correlation requires equal shapes")
    (dx, dy), peak = cv2.phaseCorrelate(np.float32(ir_gray), np.float32(vi_gray))
    if not np.isfinite(peak):
        peak = 0.0
    return float(dx), float(dy), float(peak)


def _size_metrics(ir: np.ndarray, vi: np.ndarray) -> dict[str, float]:
    return {
        "width_ir": float(ir.shape[1]),
        "height_ir": float(ir.shape[0]),
        "width_vi": float(vi.shape[1]),
        "height_vi": float(vi.shape[0]),
    }


def check_pair(
    ir_path: Path,
    vi_path: Path,
    thresholds: QcThresholds | None = None,
) -> QcResult:
    """质检一对图；尺寸不一致直接 reject，其余异常降级但不丢 pair。"""
    th = thresholds or QcThresholds()
    ir = _read(ir_path)
    vi = _read(vi_path)
    if ir is None or vi is None:
        return QcResult("reject", {}, ("decode_failed",))

    metrics = _size_metrics(ir, vi)
    if ir.shape[:2] != vi.shape[:2]:
        return QcResult("reject", metrics, ("size_mismatch",))

    gray_ir = to_gray(ir)
    gray_vi = to_gray(vi)
    metrics["brightness_ir"] = brightness_mean(gray_ir)
    metrics["brightness_vi"] = brightness_mean(gray_vi)
    metrics["sharpness_ir"] = laplacian_variance(gray_ir)
    metrics["sharpness_vi"] = laplacian_variance(gray_vi)
    dx, dy, peak = phase_correlation(gray_ir, gray_vi)
    metrics["shift_dx"] = dx
    metrics["shift_dy"] = dy
    metrics["phase_peak"] = peak

    reasons: list[str] = []
    min_brightness_vi = (
        th.min_brightness_vi
        if th.min_brightness_vi is not None
        else th.min_brightness
    )
    min_sharpness_vi = (
        th.min_sharpness_vi
        if th.min_sharpness_vi is not None
        else th.min_sharpness
    )
    if metrics["brightness_ir"] < th.min_brightness:
        reasons.append("too_dark_ir")
    if metrics["brightness_vi"] < min_brightness_vi:
        reasons.append("too_dark_vi")
    if metrics["sharpness_ir"] < th.min_sharpness:
        reasons.append("too_blurry_ir")
    if metrics["sharpness_vi"] < min_sharpness_vi:
        reasons.append("too_blurry_vi")
    if peak < th.min_phase_peak or max(abs(dx), abs(dy)) > th.max_shift_px:
        reasons.append("misaligned")

    return QcResult("degraded" if reasons else "ok", metrics, tuple(reasons))
