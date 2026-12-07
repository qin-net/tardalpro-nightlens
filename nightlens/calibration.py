"""检测/关联阈值校准配置。

``calibration.json`` 缺失、无法解析或未显式 ``"calibrated": true`` 时，
一律回到默认阈值并保留 ``calibrated=False``，不把「有文件」当成「校准过」。
"""

from __future__ import annotations

import json
import math
from dataclasses import fields, replace
from pathlib import Path
from typing import Any

from nightlens.associate import AssociateConfig

CALIBRATION_FILENAME = "calibration.json"
_NUMERIC_FIELDS = (
    "iou_threshold",
    "max_center_distance",
    "min_box_side",
    "vi_thr",
    "ir_thr",
)
_UNIT_INTERVAL_FIELDS = ("iou_threshold", "vi_thr", "ir_thr")
_NON_NEGATIVE_FIELDS = ("max_center_distance", "min_box_side")
_KNOWN_KEYS = {field.name for field in fields(AssociateConfig)}


def _number(payload: dict[str, Any], key: str) -> float:
    value = payload[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(  # noqa: TRY004 — 配置文件类型错误统一按配置错误处理
            f"calibration field {key!r} must be a number"
        )
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"calibration field {key!r} must be finite")
    return number


def _validate(config: AssociateConfig) -> None:
    for key in _UNIT_INTERVAL_FIELDS:
        if not 0.0 <= getattr(config, key) <= 1.0:
            raise ValueError(f"calibration field {key!r} must be within [0, 1]")
    for key in _NON_NEGATIVE_FIELDS:
        if getattr(config, key) < 0.0:
            raise ValueError(f"calibration field {key!r} must be non-negative")


def load_calibration(path: Path | None) -> AssociateConfig:
    """读取校准文件；目录入参会按标准文件名查找。

    文件缺失不是错误：返回默认阈值并标 ``calibrated=False``。
    """
    default = AssociateConfig(calibrated=False)
    if path is None:
        return default

    target = Path(path)
    if target.is_dir():
        target = target / CALIBRATION_FILENAME
    if not target.is_file():
        return default

    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid calibration JSON: {target}") from exc
    if not isinstance(payload, dict):
        raise ValueError(  # noqa: TRY004 — JSON 根类型不对属于配置错误
            f"calibration root must be a JSON object: {target}"
        )

    unknown = set(payload) - _KNOWN_KEYS
    if unknown:
        raise ValueError(f"unknown calibration keys: {sorted(unknown)}")

    values = {key: _number(payload, key) for key in _NUMERIC_FIELDS if key in payload}

    calibrated = payload.get("calibrated", False)
    if not isinstance(calibrated, bool):
        raise ValueError(  # noqa: TRY004 — 配置字段类型错误统一按配置错误处理
            "calibration field 'calibrated' must be a boolean"
        )

    config = replace(default, **values, calibrated=calibrated)
    _validate(config)
    return config
