from pathlib import Path

import cv2
import numpy as np
import pytest

from nightlens.preprocess import PseudoColorError, ir_to_bgr, load_ir


def test_single_channel_is_replicated_to_three() -> None:
    gray = np.arange(16, dtype=np.uint8).reshape(4, 4)

    bgr = ir_to_bgr(gray)

    assert bgr.shape == (4, 4, 3)
    assert bgr.dtype == np.uint8
    assert np.array_equal(bgr[:, :, 0], gray)
    assert np.array_equal(bgr[:, :, 1], gray)
    assert np.array_equal(bgr[:, :, 2], gray)


def test_one_channel_3d_input_is_accepted() -> None:
    gray = np.arange(16, dtype=np.uint8).reshape(4, 4, 1)

    bgr = ir_to_bgr(gray)

    assert bgr.shape == (4, 4, 3)
    assert np.array_equal(bgr[:, :, 0], gray[:, :, 0])


def test_already_replicated_bgr_is_unchanged() -> None:
    gray = np.arange(16, dtype=np.uint8).reshape(4, 4)
    replicated = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

    bgr = ir_to_bgr(replicated)

    assert np.array_equal(bgr, replicated)


def test_pseudo_color_ir_is_rejected() -> None:
    pseudo = np.zeros((4, 4, 3), dtype=np.uint8)
    pseudo[:, :, 0] = 1

    with pytest.raises(PseudoColorError):
        ir_to_bgr(pseudo)


def test_ir_with_alpha_is_rejected() -> None:
    with_alpha = np.zeros((4, 4, 4), dtype=np.uint8)

    with pytest.raises(ValueError):
        ir_to_bgr(with_alpha)


def test_load_ir_reads_grayscale_and_replicates(tmp_path: Path) -> None:
    path = tmp_path / "cam_20261121T234000_ir.png"
    gray = np.arange(16, dtype=np.uint8).reshape(4, 4)
    assert cv2.imwrite(str(path), gray)

    bgr = load_ir(path)

    assert bgr.shape == (4, 4, 3)
    assert np.array_equal(bgr[:, :, 2], gray)


def test_load_ir_rejects_pseudo_color_file(tmp_path: Path) -> None:
    path = tmp_path / "cam_20261121T234000_ir.png"
    pseudo = np.zeros((4, 4, 3), dtype=np.uint8)
    pseudo[:, :, 0] = 7
    assert cv2.imwrite(str(path), pseudo)

    with pytest.raises(PseudoColorError):
        load_ir(path)
