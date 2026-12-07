"""检测后端协议与单图推理封装。

YOLOX 为正式后端：代码取自官方 Apache-2.0 仓库（vendor/yolox，见 SOURCE_COMMIT），
权重离线放在 weights/v1/yolox_s.pth。运行时或权重缺失时显式报不可用，
不做假框回退。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np

from nightlens.associate import Box, Source
from nightlens.preprocess import load_ir

_REPO_ROOT = Path(__file__).resolve().parents[1]
VENDOR_ROOT = _REPO_ROOT / "vendor" / "yolox"
DEFAULT_YOLOX_WEIGHTS = _REPO_ROOT / "weights" / "v1" / "yolox_s.pth"

COCO_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train",
    "truck", "boat", "traffic light", "fire hydrant", "stop sign",
    "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag",
    "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon",
    "bowl", "banana", "apple", "sandwich", "orange", "broccoli", "carrot",
    "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant",
    "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote",
    "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
)


class DetectorUnavailable(RuntimeError):
    """检测后端缺少运行时或权重；调用方应显式降级而不是伪造结果。"""


class Detector(Protocol):
    name: str

    @property
    def available(self) -> bool: ...

    def detect(self, image_path: Path, source: Source, thr: float) -> list[Box]: ...


def coco_name(index: int) -> str:
    if not 0 <= index < len(COCO_CLASSES):
        raise ValueError(f"COCO class index out of range: {index!r}")
    return COCO_CLASSES[index]


def letterbox(
    image: np.ndarray, size: tuple[int, int]
) -> tuple[np.ndarray, float]:
    """官方 YOLOX ``preproc`` 的本地实现：等比缩放 + 114 填充，不引 pycocotools。"""
    padded = np.full((size[0], size[1], 3), 114, dtype=np.uint8)
    ratio = min(size[0] / image.shape[0], size[1] / image.shape[1])
    resized = cv2.resize(
        image,
        (int(image.shape[1] * ratio), int(image.shape[0] * ratio)),
        interpolation=cv2.INTER_LINEAR,
    )
    padded[: resized.shape[0], : resized.shape[1]] = resized
    return padded, ratio


class YoloXDetector:
    """YOLOX-S（COCO 80 类）单图检测；首次调用时才加载 torch 与权重。"""

    name = "yolox"

    def __init__(
        self,
        weights_path: Path | None = None,
        device: str | None = None,
        *,
        model_name: str = "yolox-s",
        input_size: tuple[int, int] = (640, 640),
        nms_thr: float = 0.45,
    ) -> None:
        self.weights_path = Path(weights_path or DEFAULT_YOLOX_WEIGHTS)
        self.device = device
        self.model_name = model_name
        self.input_size = input_size
        self.nms_thr = nms_thr
        self.num_classes = len(COCO_CLASSES)
        self._model: Any = None
        self._torch: Any = None
        self._torch_device: Any = None

    def _missing_runtime(self) -> str | None:
        for module in ("torch", "torchvision"):
            if importlib.util.find_spec(module) is None:
                return (
                    f"{module} is not installed; run `uv sync --group detect` "
                    "to enable the YOLOX backend"
                )
        return None

    @property
    def unavailable_reason(self) -> str:
        missing = self._missing_runtime()
        if missing:
            return missing
        if not self.weights_path.is_file():
            return (
                f"YOLOX weights not found at {self.weights_path}; place "
                "yolox_s.pth there (offline, see 002 S-001)"
            )
        return ""

    @property
    def available(self) -> bool:
        return not self.unavailable_reason

    def _load(self) -> None:
        if self._model is not None:
            return
        if not self.available:
            raise DetectorUnavailable(self.unavailable_reason)
        if str(VENDOR_ROOT) not in sys.path:
            sys.path.insert(0, str(VENDOR_ROOT))
        import torch
        from yolox.exp import get_exp

        exp = get_exp(exp_name=self.model_name)
        exp.num_classes = self.num_classes
        model = exp.get_model()
        checkpoint = torch.load(
            str(self.weights_path), map_location="cpu", weights_only=True
        )
        state = checkpoint.get("model", checkpoint)
        model.load_state_dict(state)
        model.eval()
        self._torch_device = torch.device(
            self.device or ("cuda" if torch.cuda.is_available() else "cpu")
        )
        model.to(self._torch_device)
        self._torch = torch
        self._model = model

    def detect(self, image_path: Path, source: Source, thr: float) -> list[Box]:
        if not self.available:
            raise DetectorUnavailable(self.unavailable_reason)
        self._load()
        from yolox.utils import postprocess

        image = load_for_detection(Path(image_path), source)
        padded, ratio = letterbox(image, self.input_size)
        tensor = self._torch.from_numpy(
            np.ascontiguousarray(padded.transpose(2, 0, 1), dtype=np.float32)
        ).unsqueeze(0).to(self._torch_device)
        with self._torch.no_grad():
            outputs = self._model(tensor)
        detections = postprocess(
            outputs,
            self.num_classes,
            thr,
            self.nms_thr,
            class_agnostic=True,
        )[0]
        if detections is None:
            return []

        height, width = image.shape[:2]
        boxes: list[Box] = []
        # outputs: [x1, y1, x2, y2, obj_conf, class_conf, class_id]
        for row in detections.cpu().tolist():
            x1, y1, x2, y2 = (value / ratio for value in row[:4])
            x1 = min(max(x1, 0.0), width)
            y1 = min(max(y1, 0.0), height)
            x2 = min(max(x2, 0.0), width)
            y2 = min(max(y2, 0.0), height)
            if x2 <= x1 or y2 <= y1:
                continue
            class_id = int(row[6])
            boxes.append(
                Box(
                    box=(
                        round(x1, 1),
                        round(y1, 1),
                        round(x2, 1),
                        round(y2, 1),
                    ),
                    score=float(row[4] * row[5]),
                    cls=coco_name(class_id),
                    source=source,
                )
            )
        boxes.sort(key=lambda box: (-box.score, box.box))
        return boxes


def make_detector(
    name: str = "yolox",
    *,
    weights: Path | None = None,
    device: str | None = None,
) -> Detector:
    if name == "yolox":
        return YoloXDetector(weights_path=weights, device=device)
    raise DetectorUnavailable(f"unknown detector backend: {name!r}")


def load_for_detection(image_path: Path, source: Source) -> np.ndarray:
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
    if source not in ("vi", "ir", "fused"):
        raise ValueError(f"unknown detection source: {source!r}")
    if not 0.0 <= thr <= 1.0:
        raise ValueError(f"threshold must be within [0, 1]: {thr!r}")
    backend = detector or make_detector()
    if not backend.available:
        reason = getattr(
            backend, "unavailable_reason", f"{backend.name} backend not available"
        )
        raise DetectorUnavailable(reason)
    return backend.detect(Path(image_path), source, thr)
