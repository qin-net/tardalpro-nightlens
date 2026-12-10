import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from nightlens.batch import main, run_batch


def _image(directory: Path, name: str, size: int = 64) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    image = rng.integers(40, 220, size=(size, size), dtype=np.uint8)
    path = directory / name
    cv2.imwrite(str(path), image)
    return path


def _pair(directory: Path, clip: str) -> None:
    _image(directory, f"{clip}_ir.png")
    _image(directory, f"{clip}_vi.png")


def _weights(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "tardal-dt.pth").write_bytes(b"tardal")
    (directory / "mask-u2.pth").write_bytes(b"mask")
    return directory


def _fuse(ir_path: Path, vi_path: Path) -> np.ndarray:
    return np.full((64, 64, 3), 128, dtype=np.uint8)


def _records(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_scan_only_writes_pairs_and_manifest(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")

    outcome = run_batch(
        tmp_path / "in",
        tmp_path / "out",
        scan_only=True,
        run_id="run-1",
    )

    assert outcome.exit_code == 1
    assert outcome.status == "partial"
    records = _records(tmp_path / "out" / "pairs.jsonl")
    assert len(records) == 1
    assert records[0]["clip_id"] == "camA_20261121T234000"
    assert records[0]["q_pair"] == "ok"
    assert records[0]["fused"] is False
    assert records[0]["evidence_id"] is None
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["runs"][0]["run_id"] == "run-1"
    assert manifest["runs"][0]["mode"] == "scan_only"
    assert manifest["runs"][0]["status"] == "partial"


def test_empty_directory_exits_2_without_manifest(tmp_path: Path) -> None:
    (tmp_path / "in").mkdir()

    outcome = run_batch(tmp_path / "in", tmp_path / "out", scan_only=True)

    assert outcome.exit_code == 2
    assert "未找到可配对文件" in outcome.message
    assert not (tmp_path / "out" / "manifest.json").exists()
    assert not (tmp_path / "out" / "pairs.jsonl").exists()


def test_missing_weights_exits_3_model_unavailable(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")

    outcome = run_batch(tmp_path / "in", tmp_path / "out", fuse=_fuse)

    assert outcome.exit_code == 3
    assert "model_unavailable" in outcome.message
    assert not (tmp_path / "out" / "manifest.json").exists()
    assert not (tmp_path / "out" / "pairs.jsonl").exists()


def test_full_run_fuses_and_writes_evidence(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")
    weights = _weights(tmp_path / "weights")

    outcome = run_batch(
        tmp_path / "in",
        tmp_path / "out",
        weights_dir=weights,
        fuse=_fuse,
        run_id="run-1",
    )

    assert outcome.exit_code == 0
    assert outcome.status == "done"
    records = _records(tmp_path / "out" / "pairs.jsonl")
    assert records[0]["fused"] is True
    evidence_id = records[0]["evidence_id"]
    assert isinstance(evidence_id, str) and evidence_id.startswith("E")
    assert (tmp_path / "out" / "evidence" / f"{evidence_id}.png").is_file()
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    run = manifest["runs"][0]
    assert run["status"] == "done"
    assert run["mode"] == "full"
    assert run["counts"]["pairs"] == 1
    assert [item["status"] for item in run["weights"]] == ["present", "present"]


def test_resume_does_not_duplicate_rows(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")

    first = run_batch(tmp_path / "in", tmp_path / "out", scan_only=True, run_id="run-1")
    second = run_batch(tmp_path / "in", tmp_path / "out", scan_only=True, run_id="run-2")

    assert first.exit_code == 1
    assert second.exit_code == 1
    records = _records(tmp_path / "out" / "pairs.jsonl")
    assert [record["clip_id"] for record in records] == ["camA_20261121T234000"]
    runs = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))["runs"]
    assert [run["run_id"] for run in runs] == ["run-1", "run-2"]


def test_scan_anomaly_makes_run_partial_and_is_recorded(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")
    _image(tmp_path / "in", "camB_20261121T234100_ir.png")

    outcome = run_batch(tmp_path / "in", tmp_path / "out", scan_only=True)

    assert outcome.exit_code == 1
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    anomalies = manifest["runs"][0]["anomalies"]
    assert anomalies == [
        {
            "clip_id": "camB_20261121T234100",
            "reasons": ["missing_vi"],
            "paths": [str(tmp_path / "in" / "camB_20261121T234100_ir.png")],
        }
    ]


def test_reject_pair_skips_fusion_but_is_recorded(tmp_path: Path) -> None:
    _image(tmp_path / "in", "camA_20261121T234000_ir.png", size=64)
    _image(tmp_path / "in", "camA_20261121T234000_vi.png", size=32)
    weights = _weights(tmp_path / "weights")

    outcome = run_batch(
        tmp_path / "in",
        tmp_path / "out",
        weights_dir=weights,
        fuse=_fuse,
    )

    assert outcome.exit_code == 1
    records = _records(tmp_path / "out" / "pairs.jsonl")
    assert records[0]["q_pair"] == "reject"
    assert records[0]["fused"] is False
    assert records[0]["reasons"] == ["size_mismatch"]


def test_fusion_error_marks_partial_and_keeps_row(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")
    weights = _weights(tmp_path / "weights")

    def broken(ir_path: Path, vi_path: Path) -> np.ndarray:
        raise RuntimeError("boom")

    outcome = run_batch(
        tmp_path / "in",
        tmp_path / "out",
        weights_dir=weights,
        fuse=broken,
    )

    assert outcome.exit_code == 1
    assert outcome.status == "partial"
    records = _records(tmp_path / "out" / "pairs.jsonl")
    assert records[0]["evidence_id"] is None
    assert records[0]["fusion_error"] == "RuntimeError"


def test_cli_scan_only_exit_code(tmp_path: Path, capsys) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")

    code = main(
        ["--input", str(tmp_path / "in"), "--out", str(tmp_path / "out"), "--scan-only"]
    )

    captured = capsys.readouterr()
    assert code == 1
    assert "partial" in captured.err


def test_classical_backend_is_default_without_weights(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")

    outcome = run_batch(tmp_path / "in", tmp_path / "out", run_id="run-classical")

    assert outcome.exit_code == 0
    assert outcome.status == "done"
    records = _records(tmp_path / "out" / "pairs.jsonl")
    assert records[0]["fused"] is True
    assert records[0]["fusion"] == "classical-laplacian"
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    run = manifest["runs"][0]
    assert run["fusion"] == "classical-laplacian"
    assert run["weights"] == []


def test_tardal_backend_without_runtime_exits_3(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")

    outcome = run_batch(
        tmp_path / "in",
        tmp_path / "out",
        weights_dir=tmp_path / "absent",
        backend="tardal",
    )

    assert outcome.exit_code == 3
    assert "model_unavailable" in outcome.message
    assert "TarDAL" in outcome.message
    assert not (tmp_path / "out" / "manifest.json").exists()


def test_tardal_cuda_on_host_without_cuda_exits_3(tmp_path: Path) -> None:
    try:
        import torch
    except ModuleNotFoundError:
        pytest.skip("torch is not installed")
    if torch.cuda.is_available():
        pytest.skip("this machine has CUDA")
    _pair(tmp_path / "in", "camA_20261121T234000")

    outcome = run_batch(
        tmp_path / "in",
        tmp_path / "out",
        weights_dir=tmp_path / "absent",
        backend="tardal",
        device="cuda",
    )

    assert outcome.exit_code == 3
    assert "model_unavailable" in outcome.message
    assert "cuda" in outcome.message.lower()


def test_tardal_backend_fuses_with_local_checkpoint(tmp_path: Path) -> None:
    torch = pytest.importorskip("torch")
    from nightlens.tardal_net import TardalGenerator

    _pair(tmp_path / "in", "camA_20261121T234000")
    weights = tmp_path / "weights"
    weights.mkdir()
    torch.save(TardalGenerator().state_dict(), weights / "tardal-dt.pth")
    (weights / "mask-u2.pth").write_bytes(b"mask")

    outcome = run_batch(
        tmp_path / "in",
        tmp_path / "out",
        weights_dir=weights,
        backend="tardal",
        run_id="run-tardal",
    )

    assert outcome.exit_code == 0
    assert outcome.status == "done"
    records = _records(tmp_path / "out" / "pairs.jsonl")
    assert records[0]["fused"] is True
    assert records[0]["fusion"] == "tardal"
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["runs"][0]["fusion"] == "tardal"
    assert [item["status"] for item in manifest["runs"][0]["weights"]] == [
        "present",
        "present",
    ]


def test_cli_default_backend_runs_classical_fusion(tmp_path: Path) -> None:
    _pair(tmp_path / "in", "camA_20261121T234000")

    code = main(["--input", str(tmp_path / "in"), "--out", str(tmp_path / "out")])

    assert code == 0
    records = _records(tmp_path / "out" / "pairs.jsonl")
    assert records[0]["fused"] is True


def test_night_qc_profile_is_opt_in(tmp_path: Path) -> None:
    _image(tmp_path / "in", "camA_20261121T234000_ir.png")
    dark_vi = np.full((64, 64, 3), 5, dtype=np.uint8)
    cv2.imwrite(str(tmp_path / "in" / "camA_20261121T234000_vi.png"), dark_vi)

    run_batch(tmp_path / "in", tmp_path / "out-default")
    run_batch(
        tmp_path / "in", tmp_path / "out-night", qc_profile="night"
    )

    default = _records(tmp_path / "out-default" / "pairs.jsonl")[0]
    night = _records(tmp_path / "out-night" / "pairs.jsonl")[0]
    assert "too_dark_vi" in default["reasons"]
    assert "too_dark_vi" not in night["reasons"]

    default_run = json.loads(
        (tmp_path / "out-default" / "manifest.json").read_text(encoding="utf-8")
    )["runs"][0]
    night_run = json.loads(
        (tmp_path / "out-night" / "manifest.json").read_text(encoding="utf-8")
    )["runs"][0]
    assert default_run["qc_profile"] == "default"
    assert night_run["qc_profile"] == "night"
