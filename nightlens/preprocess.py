"""红外预处理：单通道复制为三通道 BGR，不做伪彩。

检测阈值依赖固定的预处理方式；这里把选择写成一个常量并加断言，
避免某条路径偷偷改用伪彩后阈值全部作废。
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

IR_PREPROCESS = "replicate_bgr"


class PseudoColorError(ValueError):
    """IR 输入不是由单通道复制得到的三通道，疑似伪彩。"""


def ir_to_bgr(image: np.ndarray) -> np.ndarray:
    """把 IR 图固定转成三通道 BGR；伪彩输入直接拒绝。"""
    if image.ndim == 2:
        out = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    elif image.ndim == 3 and image.shape[2] == 1:
        out = cv2.cvtColor(image[:, :, 0], cv2.COLOR_GRAY2BGR)
    elif image.ndim == 3 and image.shape[2] == 3:
        if not (
            np.array_equal(image[:, :, 0], image[:, :, 1])
            and np.array_equal(image[:, :, 1], image[:, :, 2])
        ):
            raise PseudoColorError("IR must not be pseudo-colored")
        out = image
    else:
        raise ValueError(f"unsupported IR shape: {image.shape}")

    assert out.ndim == 3 and out.shape[2] == 3
    assert out.shape[:2] == image.shape[:2]
    return out


def load_ir(path: Path) -> np.ndarray:
    """读取 IR 文件并走固定预处理；读不到时明确失败，不返回空数组。"""
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise FileNotFoundError(f"cannot read IR image: {path}")
    return ir_to_bgr(image)
