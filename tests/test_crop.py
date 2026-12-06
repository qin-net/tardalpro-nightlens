import numpy as np
import pytest

from nightlens.associate import Candidate, SupportHit
from nightlens.crop import (
    MODEL_INPUT_SIZE,
    crop_candidate,
    expand_box,
    make_crop,
)


def _image(value: int = 0, shape: tuple[int, ...] = (200, 200, 3)) -> np.ndarray:
    return np.full(shape, value, dtype=np.uint8)


def _candidate(support: dict[str, SupportHit]) -> Candidate:
    return Candidate(
        id="C1",
        clip_id="clip",
        support=support,
        derived={"fused": False},
        n_independent=len(support),
        thr_used={},
        calibrated=False,
    )


def _hit(box: tuple[float, float, float, float]) -> SupportHit:
    return SupportHit(box=box, score=0.6, cls="person")


def test_expand_box_applies_margin_and_clamps() -> None:
    box = expand_box((10, 10, 110, 110), width=200, height=200)

    assert box == (0, 0, 135, 135)


def test_out_of_bounds_box_is_clamped_without_padding() -> None:
    result = make_crop(_image(), (-20, -20, 50, 50), source="vi")

    x1, y1, x2, y2 = result.box
    assert 0 <= x1 < x2 <= 200
    assert 0 <= y1 < y2 <= 200
    assert result.image.shape == (*MODEL_INPUT_SIZE[::-1], 3)


def test_small_crop_is_upscaled_to_model_input() -> None:
    result = make_crop(_image(), (90, 90, 110, 110), source="ir")

    assert result.image.shape == (MODEL_INPUT_SIZE[1], MODEL_INPUT_SIZE[0], 3)


def test_grayscale_ir_becomes_three_channel() -> None:
    result = make_crop(_image(shape=(200, 200)), (10, 10, 110, 110), source="ir")

    assert result.image.ndim == 3
    assert result.image.shape[2] == 3


def test_evidence_id_is_deterministic_and_content_bound() -> None:
    first = make_crop(_image(10), (10, 10, 110, 110), source="vi")
    again = make_crop(_image(10), (10, 10, 110, 110), source="vi")
    different = make_crop(_image(11), (10, 10, 110, 110), source="vi")

    assert first.evidence_id == again.evidence_id
    assert first.crop_sha256 == again.crop_sha256
    assert first.evidence_id.startswith("E")
    assert first.evidence_id != different.evidence_id


def test_crop_candidate_returns_one_per_source() -> None:
    candidate = _candidate(
        {"vi": _hit((10, 10, 110, 110)), "ir": _hit((12, 12, 112, 112))}
    )

    crops = crop_candidate(candidate, vi_image=_image(1), ir_image=_image(2))

    assert [crop.source for crop in crops] == ["vi", "ir"]
    assert crops[0].evidence_id != crops[1].evidence_id


def test_crop_candidate_single_source() -> None:
    candidate = _candidate({"ir": _hit((10, 10, 110, 110))})

    crops = crop_candidate(candidate, ir_image=_image(2))

    assert len(crops) == 1
    assert crops[0].source == "ir"


def test_missing_source_image_is_an_error() -> None:
    candidate = _candidate(
        {"vi": _hit((10, 10, 110, 110)), "ir": _hit((12, 12, 112, 112))}
    )

    with pytest.raises(ValueError, match="vi"):
        crop_candidate(candidate, ir_image=_image(2))


def test_box_entirely_outside_image_is_an_error() -> None:
    with pytest.raises(ValueError):
        make_crop(_image(), (500, 500, 600, 600), source="vi")
