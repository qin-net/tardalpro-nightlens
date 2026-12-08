import json
from pathlib import Path

import pytest

from nightlens.analysis import dual_source_iou, summarize, write_csv


def _jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    return path


def _candidate(cid: str, clip: str, support: dict) -> dict:
    return {
        "id": cid,
        "clip_id": clip,
        "support": support,
        "derived": {"fused": False},
        "n_independent": len(support),
    }


def _pair(clip: str, q_pair: str = "ok") -> dict:
    return {"clip_id": clip, "q_pair": q_pair, "reasons": [], "ts": "x",
            "vi_path": "v", "ir_path": "i"}


def test_only_dual_source_candidates_are_counted(tmp_path: Path) -> None:
    pairs = _jsonl(tmp_path / "pairs.jsonl", [_pair("c1"), _pair("c2")])
    candidates = _jsonl(
        tmp_path / "cand.jsonl",
        [
            _candidate("a", "c1", {"vi": {"box": [0, 0, 10, 10]}, "ir": {"box": [0, 0, 10, 10]}}),
            _candidate("b", "c1", {"ir": {"box": [0, 0, 10, 10]}}),
            _candidate("c", "c2", {"vi": {"box": [0, 0, 10, 10]}, "ir": {"box": [6, 0, 16, 10]}}),
        ],
    )

    rows = dual_source_iou(pairs, candidates)

    assert [row.candidate_id for row in rows] == ["a", "c"]
    assert rows[0].value == pytest.approx(1.0)
    assert rows[0].matched is True
    assert rows[1].value == pytest.approx(0.25)
    assert rows[1].matched is False


def test_degraded_pair_is_capped_in_level_hint(tmp_path: Path) -> None:
    pairs = _jsonl(tmp_path / "pairs.jsonl", [_pair("c1", q_pair="degraded")])
    candidates = _jsonl(
        tmp_path / "cand.jsonl",
        [_candidate("a", "c1", {"vi": {"box": [0, 0, 10, 10]}, "ir": {"box": [0, 0, 10, 10]}})],
    )

    row = dual_source_iou(pairs, candidates)[0]

    assert row.matched is True
    assert row.level_hint == "pending"


def test_summary_counts_matches_and_quartiles(tmp_path: Path) -> None:
    pairs = _jsonl(tmp_path / "pairs.jsonl", [_pair("c1")])
    candidates = _jsonl(
        tmp_path / "cand.jsonl",
        [
            _candidate("a", "c1", {"vi": {"box": [0, 0, 10, 10]},
                                   "ir": {"box": [0, 0, 10, 10]}}),
            _candidate("b", "c1", {"vi": {"box": [0, 0, 10, 10]},
                                   "ir": {"box": [5, 0, 15, 10]}}),
        ],
    )

    summary = summarize(dual_source_iou(pairs, candidates))

    assert summary["dual_source"] == 2
    assert summary["matched"] == 1
    assert summary["min"] == pytest.approx(1 / 3, abs=1e-3)
    assert summary["max"] == pytest.approx(1.0)


def test_missing_box_raises_with_candidate_id(tmp_path: Path) -> None:
    pairs = _jsonl(tmp_path / "pairs.jsonl", [_pair("c1")])
    candidates = _jsonl(
        tmp_path / "cand.jsonl",
        [_candidate("bad", "c1", {"vi": {"box": [0, 0, 10, 10]}, "ir": {}})],
    )

    with pytest.raises(ValueError, match="bad"):
        dual_source_iou(pairs, candidates)


def test_write_csv_has_header_and_rows(tmp_path: Path) -> None:
    pairs = _jsonl(tmp_path / "pairs.jsonl", [_pair("c1")])
    candidates = _jsonl(
        tmp_path / "cand.jsonl",
        [_candidate("a", "c1", {"vi": {"box": [0, 0, 10, 10]},
                                "ir": {"box": [0, 0, 10, 10]}})],
    )

    target = write_csv(dual_source_iou(pairs, candidates), tmp_path / "iou.csv")
    lines = target.read_text(encoding="utf-8").splitlines()

    assert lines[0].startswith("candidate_id,clip_id,q_pair,iou")
    assert lines[1].startswith("a,c1,ok,1.0000,1,high")
