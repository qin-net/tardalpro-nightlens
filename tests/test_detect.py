from pathlib import Path

import cv2
import numpy as np
import pytest

from nightlens.associate import Box
from nightlens.detect import (
    DEFAULT_YOLOX_WEIGHTS,
    DetectorUnavailable,
    YoloXDetector,
    coco_name,
    detect,
    letterbox,
    load_for_detection,
    make_detector,
)
from nightlens.preprocess import PseudoColorError


class _FixedDetector:
    """测试替身：只验证封装层的路由与确定性，不假装是检测模型。"""

    name = "fixed"
    available = True

    def __init__(self) -> None:
        self.calls: list[tuple[Path, str, float]] = []

    def detect(self, image_path: Path, source: str, thr: float) -> list[Box]:
        self.calls.append((image_path, source, thr))
        return [Box(box=(1.0, 2.0, 30.0, 40.0), score=0.9, cls="person", source=source)]


def _write(directory: Path, name: str, image: np.ndarray) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    assert cv2.imwrite(str(path), image)
    return path


def _gray(directory: Path, name: str = "ir.png") -> Path:
    return _write(directory, name, np.full((16, 16), 80, dtype=np.uint8))


def _color(directory: Path, name: str = "vi.png") -> Path:
    image = np.zeros((16, 16, 3), dtype=np.uint8)
    image[:, :, 0] = 10
    image[:, :, 1] = 30
    image[:, :, 2] = 60
    return _write(directory, name, image)


def test_detect_routes_source_and_threshold_to_backend(tmp_path: Path) -> None:
    image = _color(tmp_path)
    backend = _FixedDetector()

    boxes = detect(image, "vi", 0.35, detector=backend)

    assert backend.calls == [(image, "vi", 0.35)]
    assert [box.source for box in boxes] == ["vi"]


def test_detect_is_deterministic_with_same_backend(tmp_path: Path) -> None:
    image = _color(tmp_path)
    backend = _FixedDetector()

    first = detect(image, "ir", 0.30, detector=backend)
    second = detect(image, "ir", 0.30, detector=backend)

    assert first == second
    assert len(backend.calls) == 2


def test_detect_rejects_unknown_source(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        detect(_color(tmp_path), "rgb", 0.3, detector=_FixedDetector())


@pytest.mark.parametrize("thr", [-0.1, 1.5, float("nan")])
def test_detect_rejects_threshold_outside_unit_range(tmp_path: Path, thr: float) -> None:
    with pytest.raises(ValueError):
        detect(_color(tmp_path), "vi", thr, detector=_FixedDetector())


def test_default_yolox_backend_reports_missing_weights(tmp_path: Path) -> None:
    backend = make_detector(weights=tmp_path / "absent.pth")

    assert backend.name == "yolox"
    assert backend.available is False
    assert "weights" in backend.unavailable_reason.lower()
    with pytest.raises(DetectorUnavailable, match="weights"):
        detect(_color(tmp_path), "vi", 0.3, detector=backend)


def test_unknown_backend_is_rejected() -> None:
    with pytest.raises(DetectorUnavailable):
        make_detector("bogus")


def test_ir_preprocessing_replicates_gray_to_three_channels(tmp_path: Path) -> None:
    image = load_for_detection(_gray(tmp_path), "ir")

    assert image.shape == (16, 16, 3)
    assert np.array_equal(image[:, :, 0], image[:, :, 1])
    assert np.array_equal(image[:, :, 1], image[:, :, 2])


def test_ir_pseudo_color_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(PseudoColorError):
        load_for_detection(_color(tmp_path, "fake_ir.png"), "ir")


@pytest.mark.parametrize("source", ["vi", "fused"])
def test_visible_and_fused_inputs_keep_color_channels(tmp_path: Path, source: str) -> None:
    image = load_for_detection(_color(tmp_path, f"{source}.png"), source)

    assert image.shape == (16, 16, 3)


def test_unreadable_input_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_for_detection(tmp_path / "missing.png", "vi")


def test_letterbox_pads_to_square_with_114_and_keeps_ratio() -> None:
    image = np.full((480, 640, 3), 200, dtype=np.uint8)

    padded, ratio = letterbox(image, (640, 640))

    assert padded.shape == (640, 640, 3)
    assert ratio == pytest.approx(1.0)
    assert np.array_equal(padded[:480, :640], image)
    assert np.all(padded[480:, :] == 114)


def test_letterbox_downscales_wide_image_keeping_aspect() -> None:
    image = np.full((1080, 1920, 3), 7, dtype=np.uint8)

    padded, ratio = letterbox(image, (640, 640))

    assert padded.shape == (640, 640, 3)
    assert ratio == pytest.approx(640 / 1920)
    assert np.all(padded[int(1080 * ratio) + 1 :, :] == 114)


def test_coco_class_names_match_official_order() -> None:
    assert coco_name(0) == "person"
    assert coco_name(2) == "car"
    assert coco_name(79) == "toothbrush"


@pytest.mark.skipif(
    not DEFAULT_YOLOX_WEIGHTS.is_file(), reason="offline YOLOX weights not present"
)
def test_real_yolox_backend_is_available_and_deterministic_on_blank(tmp_path: Path) -> None:
    image = _write(tmp_path, "blank.png", np.zeros((480, 640, 3), dtype=np.uint8))
    backend = YoloXDetector(weights_path=DEFAULT_YOLOX_WEIGHTS, device="cpu")

    assert backend.available is True
    first = detect(image, "vi", 0.5, detector=backend)
    second = detect(image, "vi", 0.5, detector=backend)

    assert first == second
    assert first == []
