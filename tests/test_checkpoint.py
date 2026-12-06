import json
from pathlib import Path

import pytest

from nightlens.checkpoint import (
    CheckpointError,
    ResumeLog,
    append_jsonl,
    read_jsonl,
    write_json_atomic,
)


def test_append_then_read_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"

    append_jsonl(path, {"clip_id": "C1", "q_pair": "ok"})
    append_jsonl(path, {"clip_id": "C2", "q_pair": "degraded"})

    records = read_jsonl(path)
    assert [record["clip_id"] for record in records] == ["C1", "C2"]


def test_missing_file_is_an_empty_log(tmp_path: Path) -> None:
    assert read_jsonl(tmp_path / "missing.jsonl") == ()
    assert ResumeLog(tmp_path / "missing.jsonl").completed == frozenset()


def test_truncated_last_line_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"
    path.write_text('{"clip_id": "C1"}\n{"clip_id": "C2"', encoding="utf-8")

    records = read_jsonl(path)

    assert [record["clip_id"] for record in records] == ["C1"]


def test_malformed_middle_line_raises(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"
    path.write_text('{"clip_id": "C1"}\nnot json\n{"clip_id": "C3"}\n', encoding="utf-8")

    with pytest.raises(CheckpointError):
        read_jsonl(path)


def test_non_object_line_raises(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"
    path.write_text('[1, 2]\n{"clip_id": "C1"}\n', encoding="utf-8")

    with pytest.raises(CheckpointError):
        read_jsonl(path)


def test_blank_lines_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"
    path.write_text('\n{"clip_id": "C1"}\n\n', encoding="utf-8")

    assert len(read_jsonl(path)) == 1


def test_append_repairs_a_partial_tail_before_writing(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"
    path.write_text('{"clip_id": "C1"}\n{"clip_id": "C2"', encoding="utf-8")

    append_jsonl(path, {"clip_id": "C3"})

    records = read_jsonl(path)
    assert [record["clip_id"] for record in records] == ["C1", "C3"]


def test_resume_log_completed_and_unique_append(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"
    log = ResumeLog(path)
    assert log.append_unique({"clip_id": "C1"}) is True
    assert log.append_unique({"clip_id": "C1"}) is False
    assert log.is_done("C1") is True
    assert log.is_done("C2") is False
    assert len(read_jsonl(path)) == 1


def test_resume_log_key_is_configurable(tmp_path: Path) -> None:
    path = tmp_path / "candidates.jsonl"
    log = ResumeLog(path, key="candidate_id")
    log.append({"candidate_id": "CAND-1"})

    assert ResumeLog(path, key="candidate_id").is_done("CAND-1")


def test_append_keeps_utf8_readable(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"
    append_jsonl(path, {"clip_id": "C1", "reason": "尺寸不一致"})

    assert "尺寸不一致" in path.read_text(encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8"))["reason"] == "尺寸不一致"


def test_write_json_atomic_replaces_and_leaves_no_temp(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    path.write_text('{"status": "old"}', encoding="utf-8")

    write_json_atomic(path, {"status": "done", "n": 10})

    assert json.loads(path.read_text(encoding="utf-8")) == {"status": "done", "n": 10}
    assert list(tmp_path.glob(".*tmp")) == []
