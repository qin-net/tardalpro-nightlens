from pathlib import Path

from nightlens.ingest import MAX_FILE_BYTES, scan_pairs


def _touch(directory: Path, name: str) -> Path:
    path = directory / name
    path.write_bytes(b"x")
    return path


def _sized(directory: Path, name: str, size: int) -> Path:
    path = directory / name
    path.write_bytes(b"x" * size)
    return path


def test_pairs_ir_and_vi_by_camera_and_timestamp(tmp_path: Path) -> None:
    _touch(tmp_path, "camA_20261121T234000_ir.png")
    _touch(tmp_path, "camA_20261121T234000_vi.jpg")
    _touch(tmp_path, "camB_20261121T234100_ir.bmp")
    _touch(tmp_path, "camB_20261121T234100_vi.PNG")

    result = scan_pairs(tmp_path)

    assert [p.clip_id for p in result.pairs] == [
        "camA_20261121T234000",
        "camB_20261121T234100",
    ]
    first = result.pairs[0]
    assert first.camera_id == "camA"
    assert first.ts == "20261121T234000"
    assert first.ir_path.name == "camA_20261121T234000_ir.png"
    assert first.vi_path.name == "camA_20261121T234000_vi.jpg"
    assert result.rejected == ()


def test_camera_id_may_contain_underscores(tmp_path: Path) -> None:
    _touch(tmp_path, "front_gate_A_20261121T234000_ir.png")
    _touch(tmp_path, "front_gate_A_20261121T234000_vi.png")

    result = scan_pairs(tmp_path)

    assert len(result.pairs) == 1
    assert result.pairs[0].camera_id == "front_gate_A"
    assert result.pairs[0].ts == "20261121T234000"


def test_missing_vi_is_rejected_not_dropped(tmp_path: Path) -> None:
    ir = _touch(tmp_path, "camA_20261121T234000_ir.png")

    result = scan_pairs(tmp_path)

    assert result.pairs == ()
    assert len(result.rejected) == 1
    rejected = result.rejected[0]
    assert rejected.clip_id == "camA_20261121T234000"
    assert rejected.reasons == ("missing_vi",)
    assert rejected.paths == (ir,)


def test_missing_ir_is_rejected_not_dropped(tmp_path: Path) -> None:
    vi = _touch(tmp_path, "camA_20261121T234000_vi.png")

    result = scan_pairs(tmp_path)

    assert result.pairs == ()
    assert result.rejected[0].reasons == ("missing_ir",)
    assert result.rejected[0].paths == (vi,)


def test_duplicate_ir_is_rejected(tmp_path: Path) -> None:
    _touch(tmp_path, "camA_20261121T234000_ir.png")
    _touch(tmp_path, "camA_20261121T234000_ir.jpg")
    _touch(tmp_path, "camA_20261121T234000_vi.png")

    result = scan_pairs(tmp_path)

    assert result.pairs == ()
    rejected = result.rejected[0]
    assert rejected.reasons == ("duplicate_ir",)
    assert [p.name for p in rejected.paths] == [
        "camA_20261121T234000_ir.jpg",
        "camA_20261121T234000_ir.png",
    ]


def test_unsupported_extension_is_rejected(tmp_path: Path) -> None:
    bad = _touch(tmp_path, "camA_20261121T234000_ir.gif")
    _touch(tmp_path, "camA_20261121T234000_vi.png")

    result = scan_pairs(tmp_path)

    assert result.pairs == ()
    by_reason = {r.reasons: r for r in result.rejected}
    assert ("unsupported_extension",) in by_reason
    assert by_reason[("unsupported_extension",)].paths == (bad,)
    # 坏文件被拒绝后，该组只剩 VI，仍应报 missing_ir，不能静默丢掉。
    assert ("missing_ir",) in by_reason


def test_unrecognized_name_is_rejected(tmp_path: Path) -> None:
    notes = _touch(tmp_path, "notes.txt")

    result = scan_pairs(tmp_path)

    assert result.pairs == ()
    assert len(result.rejected) == 1
    assert result.rejected[0].reasons == ("unrecognized_name",)
    assert result.rejected[0].paths == (notes,)


def test_hidden_files_are_ignored(tmp_path: Path) -> None:
    _touch(tmp_path, ".DS_Store")

    result = scan_pairs(tmp_path)

    assert result.pairs == ()
    assert result.rejected == ()


def test_results_are_sorted_regardless_of_creation_order(tmp_path: Path) -> None:
    _touch(tmp_path, "camB_20261121T234100_vi.png")
    _touch(tmp_path, "camB_20261121T234100_ir.png")
    _touch(tmp_path, "camA_20261121T234000_vi.png")
    _touch(tmp_path, "camA_20261121T234000_ir.png")

    result = scan_pairs(tmp_path)

    assert [p.clip_id for p in result.pairs] == [
        "camA_20261121T234000",
        "camB_20261121T234100",
    ]


def test_empty_directory_returns_empty_result(tmp_path: Path) -> None:
    result = scan_pairs(tmp_path)

    assert result.pairs == ()
    assert result.rejected == ()


def test_oversized_file_is_rejected_as_file_too_large(tmp_path: Path) -> None:
    _touch(tmp_path, "camA_20261121T234000_vi.png")
    oversized = _sized(
        tmp_path, "camA_20261121T234000_ir.png", MAX_FILE_BYTES + 1
    )

    result = scan_pairs(tmp_path)

    assert result.pairs == ()
    assert len(result.rejected) == 1
    assert result.rejected[0].reasons == ("file_too_large",)
    assert result.rejected[0].paths == (oversized,)


def test_size_limit_is_configurable_and_boundary_is_inclusive(tmp_path: Path) -> None:
    _sized(tmp_path, "camA_20261121T234000_ir.png", 4)
    _sized(tmp_path, "camA_20261121T234000_vi.png", 4)

    allowed = scan_pairs(tmp_path, max_bytes=4)
    rejected = scan_pairs(tmp_path, max_bytes=3)

    assert len(allowed.pairs) == 1
    assert rejected.pairs == ()
    assert rejected.rejected[0].reasons == ("file_too_large",)
    assert len(rejected.rejected[0].paths) == 2


def test_oversized_pair_does_not_block_other_pairs(tmp_path: Path) -> None:
    _touch(tmp_path, "camA_20261121T234000_ir.png")
    _touch(tmp_path, "camA_20261121T234000_vi.png")
    _sized(tmp_path, "camB_20261121T234100_ir.png", 5)
    _sized(tmp_path, "camB_20261121T234100_vi.png", 5)

    result = scan_pairs(tmp_path, max_bytes=4)

    assert [pair.clip_id for pair in result.pairs] == ["camA_20261121T234000"]
    assert len(result.rejected) == 1
    assert result.rejected[0].clip_id == "camB_20261121T234100"
    assert result.rejected[0].reasons == ("file_too_large",)
