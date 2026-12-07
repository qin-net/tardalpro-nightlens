from pathlib import Path

import numpy as np
import pytest

from nightlens.crop import CropResult, save_crop
from nightlens.evidence import EvidenceNotFound, EvidenceStore


def _crop(evidence_id: str = "E0123456789abcdef") -> CropResult:
    return CropResult(
        evidence_id=evidence_id,
        crop_sha256="0" * 64,
        image=np.full((8, 8, 3), 127, dtype=np.uint8),
        box=(0, 0, 8, 8),
        source="ir",
    )


def test_saved_crop_can_be_resolved(tmp_path: Path) -> None:
    path = save_crop(_crop(), tmp_path / "crops")
    store = EvidenceStore(tmp_path / "crops")

    assert store.resolve("E0123456789abcdef") == path.resolve()
    assert path.read_bytes().startswith(b"\x89PNG")


def test_unknown_evidence_id_is_rejected(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)

    with pytest.raises(EvidenceNotFound):
        store.resolve("Effffffffffffffff")


@pytest.mark.parametrize(
    "evidence_id",
    ["../secret", "E1/../../x", "/etc/passwd", "E1.png", "..", "E1%2f.."],
)
def test_traversal_and_invalid_ids_are_rejected(
    tmp_path: Path, evidence_id: str
) -> None:
    (tmp_path / "seed.txt").write_text("secret", encoding="utf-8")
    store = EvidenceStore(tmp_path)

    with pytest.raises(EvidenceNotFound):
        store.resolve(evidence_id)


def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"not inside")
    crops = tmp_path / "crops"
    crops.mkdir()
    # Windows 普通用户默认无建符号链接权限（WinError 1314），此时无法构造
    # 逃逸场景，跳过而非删除这条用例；symlink 防护本身不可放宽。
    try:
        (crops / "E0123456789abcdef.png").symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"cannot create symlink on this host: {exc}")

    store = EvidenceStore(crops)

    with pytest.raises(EvidenceNotFound):
        store.resolve("E0123456789abcdef")


def test_directory_is_not_evidence(tmp_path: Path) -> None:
    (tmp_path / "E0123456789abcdef.png").mkdir()

    with pytest.raises(EvidenceNotFound):
        EvidenceStore(tmp_path).resolve("E0123456789abcdef")


def test_save_is_idempotent_for_same_crop(tmp_path: Path) -> None:
    first = save_crop(_crop(), tmp_path)
    before = first.read_bytes()
    second = save_crop(_crop(), tmp_path)

    assert second == first
    assert second.read_bytes() == before


def test_bad_evidence_id_cannot_be_saved(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        save_crop(_crop("../escape"), tmp_path)


def test_two_evidence_ids_resolve_independently(tmp_path: Path) -> None:
    first = save_crop(_crop("E000000000000001"), tmp_path)
    second = save_crop(_crop("E000000000000002"), tmp_path)
    store = EvidenceStore(tmp_path)

    assert store.resolve("E000000000000001") == first.resolve()
    assert store.resolve("E000000000000002") == second.resolve()
    assert first != second
