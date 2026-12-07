import json
from pathlib import Path

import pytest

from nightlens.associate import AssociateConfig
from nightlens.calibration import CALIBRATION_FILENAME, load_calibration


def _write(directory: Path, payload: object, name: str = CALIBRATION_FILENAME) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_missing_calibration_falls_back_to_defaults_uncalibrated(tmp_path: Path) -> None:
    config = load_calibration(tmp_path / "missing.json")

    assert config == AssociateConfig(calibrated=False)
    assert config.calibrated is False


def test_none_returns_defaults_uncalibrated() -> None:
    config = load_calibration(None)

    assert config == AssociateConfig(calibrated=False)


def test_directory_lookup_uses_standard_filename(tmp_path: Path) -> None:
    _write(tmp_path, {"vi_thr": 0.42, "calibrated": True})

    config = load_calibration(tmp_path)

    assert config.vi_thr == 0.42
    assert config.calibrated is True


def test_file_overrides_only_given_fields(tmp_path: Path) -> None:
    path = _write(tmp_path, {"vi_thr": 0.41, "ir_thr": 0.37, "calibrated": True})

    config = load_calibration(path)

    assert config.vi_thr == 0.41
    assert config.ir_thr == 0.37
    assert config.iou_threshold == AssociateConfig().iou_threshold
    assert config.max_center_distance == AssociateConfig().max_center_distance
    assert config.calibrated is True


def test_missing_calibrated_flag_stays_false(tmp_path: Path) -> None:
    path = _write(tmp_path, {"vi_thr": 0.41})

    config = load_calibration(path)

    assert config.vi_thr == 0.41
    assert config.calibrated is False


def test_explicit_false_calibrated_is_kept(tmp_path: Path) -> None:
    path = _write(tmp_path, {"calibrated": False})

    assert load_calibration(path).calibrated is False


def test_empty_object_keeps_defaults(tmp_path: Path) -> None:
    path = _write(tmp_path, {})

    assert load_calibration(path) == AssociateConfig(calibrated=False)


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, {"vi_threshold": 0.4})

    with pytest.raises(ValueError, match="unknown calibration keys"):
        load_calibration(path)


def test_non_numeric_value_is_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, {"vi_thr": "0.4"})

    with pytest.raises(ValueError):
        load_calibration(path)


@pytest.mark.parametrize("field_name", ["vi_thr", "ir_thr", "iou_threshold"])
def test_probability_fields_must_be_in_unit_range(
    tmp_path: Path, field_name: str
) -> None:
    path = _write(tmp_path, {field_name: 1.2})

    with pytest.raises(ValueError):
        load_calibration(path)


def test_negative_distance_or_box_side_is_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, {"max_center_distance": -1.0})

    with pytest.raises(ValueError):
        load_calibration(path)


def test_non_finite_value_is_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, {"max_center_distance": float("nan")})

    with pytest.raises(ValueError):
        load_calibration(path)


def test_non_bool_calibrated_is_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, {"calibrated": "yes"})

    with pytest.raises(ValueError):
        load_calibration(path)


def test_malformed_json_is_reported_as_value_error(tmp_path: Path) -> None:
    path = tmp_path / CALIBRATION_FILENAME
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(ValueError):
        load_calibration(path)


def test_non_object_json_is_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, [1, 2, 3])

    with pytest.raises(ValueError):
        load_calibration(path)
