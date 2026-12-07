from pathlib import Path

import cv2
import numpy as np

from nightlens.qc import QcThresholds, check_pair


def _noise(seed: int = 0, size: int = 128) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, (size, size), dtype=np.uint8)


def _write(path: Path, image: np.ndarray) -> Path:
    assert cv2.imwrite(str(path), image)
    return path


def _pair(tmp_path: Path, ir: np.ndarray, vi: np.ndarray) -> tuple[Path, Path]:
    return _write(tmp_path / "cam_20261121T234000_ir.png", ir), _write(
        tmp_path / "cam_20261121T234000_vi.png", vi
    )


def test_normal_pair_is_ok(tmp_path: Path) -> None:
    ir_path, vi_path = _pair(tmp_path, _noise(), _noise())

    result = check_pair(ir_path, vi_path)

    assert result.q_pair == "ok"
    assert result.reasons == ()
    for key in ("brightness_ir", "sharpness_vi", "phase_peak", "shift_dx", "shift_dy"):
        assert key in result.metrics


def test_color_vi_is_converted_to_gray(tmp_path: Path) -> None:
    base = _noise()
    color_vi = cv2.cvtColor(base, cv2.COLOR_GRAY2BGR)
    ir_path, vi_path = _pair(tmp_path, base, color_vi)

    result = check_pair(ir_path, vi_path)

    assert result.q_pair == "ok"


def test_too_dark_is_degraded(tmp_path: Path) -> None:
    base = _noise()
    dark = (base * 0.05).astype(np.uint8)
    ir_path, vi_path = _pair(tmp_path, dark, base)

    result = check_pair(ir_path, vi_path)

    assert result.q_pair == "degraded"
    assert "too_dark_ir" in result.reasons
    assert "too_dark_vi" not in result.reasons


def test_too_blurry_is_degraded(tmp_path: Path) -> None:
    base = _noise()
    blurry = cv2.GaussianBlur(base, (31, 31), 0)
    ir_path, vi_path = _pair(tmp_path, base, blurry)

    result = check_pair(ir_path, vi_path)

    assert result.q_pair == "degraded"
    assert "too_blurry_vi" in result.reasons
    assert "misaligned" not in result.reasons


def test_misaligned_is_degraded(tmp_path: Path) -> None:
    base = _noise()
    matrix = np.float32([[1, 0, 40], [0, 1, 30]])
    shifted = cv2.warpAffine(base, matrix, (128, 128), borderMode=cv2.BORDER_REPLICATE)
    ir_path, vi_path = _pair(tmp_path, base, shifted)

    result = check_pair(ir_path, vi_path)

    assert result.q_pair == "degraded"
    assert "misaligned" in result.reasons
    assert abs(result.metrics["shift_dx"]) > 30


def test_size_mismatch_is_reject(tmp_path: Path) -> None:
    ir_path, vi_path = _pair(tmp_path, _noise(size=128), _noise(size=100))

    result = check_pair(ir_path, vi_path)

    assert result.q_pair == "reject"
    assert result.reasons == ("size_mismatch",)
    assert result.metrics["width_ir"] == 128
    assert result.metrics["width_vi"] == 100


def test_decode_failed_is_reject(tmp_path: Path) -> None:
    bad = tmp_path / "cam_20261121T234000_ir.png"
    bad.write_bytes(b"not an image")
    vi_path = _write(tmp_path / "cam_20261121T234000_vi.png", _noise())

    result = check_pair(bad, vi_path)

    assert result.q_pair == "reject"
    assert result.reasons == ("decode_failed",)


def test_thresholds_are_injectable(tmp_path: Path) -> None:
    ir_path, vi_path = _pair(tmp_path, _noise(), _noise())

    strict = check_pair(ir_path, vi_path, QcThresholds(min_brightness=200.0))
    default = check_pair(ir_path, vi_path)

    assert default.q_pair == "ok"
    assert strict.q_pair == "degraded"
    assert "too_dark_ir" in strict.reasons
    assert "too_dark_vi" in strict.reasons


def test_night_profile_tolerates_dark_vi_and_low_cross_modal_peak(
    tmp_path: Path,
) -> None:
    ir = _noise(seed=1)
    vi = (ir * 0.05).astype(np.uint8)
    ir_path, vi_path = _pair(tmp_path, ir, vi)

    default = check_pair(ir_path, vi_path)
    night = check_pair(ir_path, vi_path, QcThresholds.night())

    assert "too_dark_vi" in default.reasons
    assert "too_dark_vi" not in night.reasons
    assert "misaligned" not in night.reasons
    assert night.q_pair == "ok"


def test_night_profile_still_flags_dark_ir(tmp_path: Path) -> None:
    base = _noise()
    dark = (base * 0.05).astype(np.uint8)
    ir_path, vi_path = _pair(tmp_path, dark, base)

    result = check_pair(ir_path, vi_path, QcThresholds.night())

    assert "too_dark_ir" in result.reasons


def test_night_profile_flags_gross_shift(tmp_path: Path) -> None:
    base = _noise(size=256)
    matrix = np.float32([[1, 0, 100], [0, 1, 100]])
    shifted = cv2.warpAffine(
        base, matrix, (256, 256), borderMode=cv2.BORDER_REPLICATE
    )
    ir_path, vi_path = _pair(tmp_path, base, shifted)

    result = check_pair(ir_path, vi_path, QcThresholds.night())

    assert "misaligned" in result.reasons
