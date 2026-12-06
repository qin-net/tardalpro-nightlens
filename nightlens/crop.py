"""候选裁剪：1.5 倍边距、贴边截取、内容寻址 evidence_id 与缓存键。"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from nightlens.associate import Candidate

CROP_MARGIN = 1.5
MODEL_INPUT_SIZE = (448, 448)
_SOURCES = ("vi", "ir")
_EVIDENCE_ID = re.compile(r"^E[A-Za-z0-9_-]{1,63}$")


@dataclass(frozen=True)
class CropResult:
    evidence_id: str
    crop_sha256: str
    image: np.ndarray
    box: tuple[int, int, int, int]
    source: str


def expand_box(
    box: tuple[float, float, float, float],
    *,
    width: int,
    height: int,
    margin: float = CROP_MARGIN,
) -> tuple[int, int, int, int]:
    """以框中心放大 margin 倍，并贴边截取到图像内；不补黑边。"""
    if margin < 1.0:
        raise ValueError(f"margin must be >= 1.0, got {margin}")

    x1, y1, x2, y2 = box
    center_x = (x1 + x2) / 2.0
    center_y = (y1 + y2) / 2.0
    half_w = (x2 - x1) * margin / 2.0
    half_h = (y2 - y1) * margin / 2.0

    nx1 = max(0.0, min(float(width), center_x - half_w))
    ny1 = max(0.0, min(float(height), center_y - half_h))
    nx2 = max(0.0, min(float(width), center_x + half_w))
    ny2 = max(0.0, min(float(height), center_y + half_h))
    if nx2 <= nx1 or ny2 <= ny1:
        raise ValueError(f"box {box} is outside image {width}x{height}")

    return math.floor(nx1), math.floor(ny1), math.ceil(nx2), math.ceil(ny2)


def _to_bgr(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.ndim == 3 and image.shape[2] == 1:
        return cv2.cvtColor(image[:, :, 0], cv2.COLOR_GRAY2BGR)
    if image.ndim == 3 and image.shape[2] == 3:
        return image
    raise ValueError(f"unsupported image shape: {image.shape}")


def make_crop(
    image: np.ndarray,
    box: tuple[float, float, float, float],
    *,
    source: str,
    margin: float = CROP_MARGIN,
    size: tuple[int, int] = MODEL_INPUT_SIZE,
) -> CropResult:
    """裁一张图、转 BGR、放大到模型输入尺寸；哈希即缓存键。"""
    if image.ndim < 2:
        raise ValueError(f"unsupported image shape: {image.shape}")
    height, width = image.shape[:2]
    clamped = expand_box(box, width=width, height=height, margin=margin)
    x1, y1, x2, y2 = clamped

    patch = _to_bgr(image[y1:y2, x1:x2])
    resized = cv2.resize(patch, size, interpolation=cv2.INTER_LINEAR)
    digest = hashlib.sha256(
        f"{resized.shape}|{resized.dtype}|".encode() + resized.tobytes()
    ).hexdigest()

    return CropResult(
        evidence_id=f"E{digest[:16]}",
        crop_sha256=digest,
        image=resized,
        box=clamped,
        source=source,
    )


def crop_candidate(
    candidate: Candidate,
    *,
    vi_image: np.ndarray | None = None,
    ir_image: np.ndarray | None = None,
    margin: float = CROP_MARGIN,
    size: tuple[int, int] = MODEL_INPUT_SIZE,
) -> tuple[CropResult, ...]:
    """按候选的独立源各裁一张；VI 在前、IR 在后，顺序固定。"""
    images = {"vi": vi_image, "ir": ir_image}
    results: list[CropResult] = []
    for source in _SOURCES:
        hit = candidate.support.get(source)
        if hit is None:
            continue
        image = images[source]
        if image is None:
            raise ValueError(f"{candidate.id}: missing {source} image for crop")
        results.append(
            make_crop(image, hit.box, source=source, margin=margin, size=size)
        )
    return tuple(results)


def is_valid_evidence_id(evidence_id: str) -> bool:
    """evidence_id 只允许字母数字与 _-，避免路径穿越。"""
    return bool(_EVIDENCE_ID.fullmatch(evidence_id))


def save_crop(crop: CropResult, out_dir: Path) -> Path:
    """按 evidence_id 写 PNG；同名同内容可重复写。"""
    if not is_valid_evidence_id(crop.evidence_id):
        raise ValueError(f"invalid evidence_id: {crop.evidence_id!r}")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{crop.evidence_id}.png"
    if not cv2.imwrite(str(path), crop.image):
        raise OSError(f"failed to write crop: {path}")
    return path
