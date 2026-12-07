import hashlib
import json
from pathlib import Path

import pytest

from nightlens.manifest import (
    ALPHA,
    DEFAULT_WEIGHTS,
    build_manifest,
    collect_weights,
    sha256_file,
    write_manifest,
)


def _weight(directory: Path, name: str, payload: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_bytes(payload)
    return path


def test_sha256_file_matches_hashlib(tmp_path: Path) -> None:
    path = _weight(tmp_path, "weights.bin", b"abc")

    assert sha256_file(path) == hashlib.sha256(b"abc").hexdigest()


def test_collect_weights_records_hash_and_size(tmp_path: Path) -> None:
    _weight(tmp_path, "tardal-dt.pth", b"tardal")
    _weight(tmp_path, "mask-u2.pth", b"mask")

    records = collect_weights(tmp_path)

    assert [record.name for record in records] == list(DEFAULT_WEIGHTS)
    assert records[0].sha256 == hashlib.sha256(b"tardal").hexdigest()
    assert records[0].size_bytes == len(b"tardal")
    assert records[0].status == "present"
    assert all(record.status == "present" for record in records)


def test_missing_weight_is_recorded_not_raised(tmp_path: Path) -> None:
    _weight(tmp_path, "tardal-dt.pth", b"tardal")

    records = collect_weights(tmp_path)

    missing = records[1]
    assert missing.name == "mask-u2.pth"
    assert missing.sha256 is None
    assert missing.size_bytes == 0
    assert missing.status == "missing"


def test_build_manifest_carries_alpha_version_and_weights(tmp_path: Path) -> None:
    _weight(tmp_path, "tardal-dt.pth", b"tardal")
    _weight(tmp_path, "mask-u2.pth", b"mask")
    weights = collect_weights(tmp_path)

    manifest = build_manifest(
        run_id="run-001",
        batch_id="B",
        weights=weights,
        tool_ver="0.1.0",
        created_at="2026-12-06T12:00:00+00:00",
    )
    payload = manifest.to_dict()

    assert payload["run_id"] == "run-001"
    assert payload["batch_id"] == "B"
    assert payload["schema_version"] == 1
    assert payload["tool_ver"] == "0.1.0"
    assert payload["alpha"] == ALPHA == 0.8
    assert payload["status"] == "done"
    assert payload["nondeterministic"] is False
    assert payload["fusion"] == "unspecified"
    assert payload["qc_profile"] == "default"
    assert [item["name"] for item in payload["weights"]] == list(DEFAULT_WEIGHTS)
    assert payload["weights"][0]["sha256"] == hashlib.sha256(b"tardal").hexdigest()


def test_build_manifest_records_fusion_backend(tmp_path: Path) -> None:
    weights = collect_weights(tmp_path)

    manifest = build_manifest(
        run_id="run-002",
        batch_id="B",
        weights=weights,
        fusion="classical-laplacian",
        qc_profile="night",
    )

    payload = manifest.to_dict()
    assert payload["fusion"] == "classical-laplacian"
    assert payload["qc_profile"] == "night"


def test_missing_weight_downgrades_done_to_partial(tmp_path: Path) -> None:
    _weight(tmp_path, "tardal-dt.pth", b"tardal")
    weights = collect_weights(tmp_path)

    manifest = build_manifest(run_id="run-001", batch_id="B", weights=weights)

    assert manifest.status == "partial"


def test_alpha_out_of_range_is_rejected(tmp_path: Path) -> None:
    weights = collect_weights(tmp_path)

    with pytest.raises(ValueError):
        build_manifest(run_id="run-001", batch_id="B", weights=weights, alpha=1.5)


def test_write_manifest_is_atomic_and_readable(tmp_path: Path) -> None:
    weights = collect_weights(tmp_path)
    manifest = build_manifest(run_id="run-001", batch_id="B", weights=weights)
    path = tmp_path / "out" / "manifest.json"

    written = write_manifest(path, manifest)
    payload = json.loads(written.read_text(encoding="utf-8"))

    assert written == path
    assert payload["run_id"] == "run-001"
    assert payload["status"] == "partial"
    assert sorted(p.name for p in path.parent.iterdir()) == ["manifest.json"]
