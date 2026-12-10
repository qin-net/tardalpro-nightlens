from pathlib import Path

import cv2
import numpy as np
import pytest

from nightlens.fuse import (
    ClassicalFusion,
    FusionUnavailable,
    make_backend,
)

REAL_TARDAL_WEIGHT = (
    Path(__file__).resolve().parents[1] / "weights" / "v1" / "tardal-dt.pth"
)


def _cuda_available() -> bool:
    try:
        import torch
    except ModuleNotFoundError:
        return False
    return bool(torch.cuda.is_available())


def _write(tmp_path, name: str, image: np.ndarray):
    path = tmp_path / name
    cv2.imwrite(str(path), image)
    return path


def test_classical_fusion_is_deterministic_and_returns_bgr(tmp_path):
    rng = np.random.default_rng(3)
    ir = rng.integers(0, 256, size=(64, 64), dtype=np.uint8)
    vi = rng.integers(0, 256, size=(64, 64, 3), dtype=np.uint8)
    ir_path = _write(tmp_path, "ir.png", ir)
    vi_path = _write(tmp_path, "vi.png", vi)

    backend = ClassicalFusion()
    first = backend.fuse(ir_path, vi_path)
    second = backend.fuse(ir_path, vi_path)

    assert first.shape == (64, 64, 3)
    assert first.dtype == np.uint8
    assert np.array_equal(first, second)
    assert backend.name == "classical-laplacian"


def test_classical_fusion_keeps_infrared_hot_spot(tmp_path):
    ir = np.zeros((64, 64), dtype=np.uint8)
    ir[24:40, 24:40] = 255
    vi = np.full((64, 64, 3), 40, dtype=np.uint8)
    ir_path = _write(tmp_path, "ir.png", ir)
    vi_path = _write(tmp_path, "vi.png", vi)

    fused = ClassicalFusion(alpha=0.2).fuse(ir_path, vi_path)
    luminance = cv2.cvtColor(fused, cv2.COLOR_BGR2GRAY)

    assert luminance[24:40, 24:40].mean() > luminance[:16, :16].mean() + 40


def test_classical_fusion_resizes_ir_to_vi(tmp_path):
    ir = np.full((32, 32), 200, dtype=np.uint8)
    vi = np.full((64, 64, 3), 100, dtype=np.uint8)
    ir_path = _write(tmp_path, "ir.png", ir)
    vi_path = _write(tmp_path, "vi.png", vi)

    fused = ClassicalFusion().fuse(ir_path, vi_path)

    assert fused.shape == (64, 64, 3)


def test_classical_fusion_rejects_unreadable_image(tmp_path):
    vi_path = _write(tmp_path, "vi.png", np.zeros((16, 16, 3), dtype=np.uint8))

    with pytest.raises(ValueError, match="cannot read"):
        ClassicalFusion().fuse(tmp_path / "missing.png", vi_path)


def test_classical_fusion_validates_alpha():
    with pytest.raises(ValueError, match="alpha"):
        ClassicalFusion(alpha=1.5)


def test_tardal_without_weights_is_explicitly_unavailable(tmp_path):
    backend = make_backend("tardal", weights_dir=tmp_path)

    assert backend.name == "tardal"
    assert backend.available is False
    with pytest.raises(FusionUnavailable, match="TarDAL"):
        backend.fuse(tmp_path / "ir.png", tmp_path / "vi.png")


def test_tardal_fuses_with_local_checkpoint(tmp_path):
    torch = pytest.importorskip("torch")
    from nightlens.tardal_net import TardalGenerator

    torch.save(TardalGenerator().state_dict(), tmp_path / "tardal-dt.pth")
    ir = np.full((64, 64), 90, dtype=np.uint8)
    vi = np.zeros((64, 64, 3), dtype=np.uint8)
    vi[:, :, 1] = 120
    ir_path = _write(tmp_path, "ir.png", ir)
    vi_path = _write(tmp_path, "vi.png", vi)

    backend = make_backend("tardal", weights_dir=tmp_path)
    first = backend.fuse(ir_path, vi_path)
    second = backend.fuse(ir_path, vi_path)

    assert backend.name == "tardal"
    assert backend.available is True
    assert first.shape == (64, 64, 3)
    assert first.dtype == np.uint8
    assert np.array_equal(first, second)


@pytest.mark.skipif(
    not REAL_TARDAL_WEIGHT.is_file(), reason="TarDAL-DT weight is not present"
)
def test_tardal_real_weight_smoke(tmp_path):
    pytest.importorskip("torch")
    rng = np.random.default_rng(5)
    ir = rng.integers(20, 220, size=(96, 128), dtype=np.uint8)
    vi = rng.integers(20, 220, size=(96, 128, 3), dtype=np.uint8)
    ir_path = _write(tmp_path, "ir.png", ir)
    vi_path = _write(tmp_path, "vi.png", vi)

    backend = make_backend("tardal", weights_dir=REAL_TARDAL_WEIGHT.parent)
    fused = backend.fuse(ir_path, vi_path)

    assert fused.shape == (96, 128, 3)
    assert fused.dtype == np.uint8
    assert fused.std() > 0


def test_unknown_backend_is_rejected(tmp_path):
    with pytest.raises(FusionUnavailable, match="unknown fusion backend"):
        make_backend("magic", weights_dir=tmp_path)


def test_tardal_rejects_unknown_device(tmp_path):
    with pytest.raises(ValueError, match="device"):
        make_backend("tardal", weights_dir=tmp_path, device="mps")


@pytest.mark.skipif(
    _cuda_available(),
    reason="this machine has CUDA; the explicit-failure path is not reachable",
)
def test_tardal_cuda_without_runtime_is_explicit():
    with pytest.raises(FusionUnavailable, match="cuda"):
        make_backend(
            "tardal", weights_dir=REAL_TARDAL_WEIGHT.parent, device="cuda"
        )
