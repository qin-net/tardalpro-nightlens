import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from nightlens.pipeline import main, run_report


def _image(path: Path, *, gray: bool = False, value: int = 80) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if gray:
        image = np.full((64, 64), value, dtype=np.uint8)
    else:
        image = np.zeros((64, 64, 3), dtype=np.uint8)
        image[:, :, 1] = value
    assert cv2.imwrite(str(path), image)
    return path


def _pair(
    clip_id: str,
    *,
    q_pair: str = "ok",
    reasons: list[str] | None = None,
    ts: str = "2026-01-01T22:00:00",
) -> dict:
    return {
        "clip_id": clip_id,
        "q_pair": q_pair,
        "reasons": reasons or [],
        "ts": ts,
        "vi_path": f"/in/{clip_id}_vi.png",
        "ir_path": f"/in/{clip_id}_ir.png",
    }


def _candidate(
    candidate_id: str,
    clip_id: str,
    *,
    support: list[str],
    fused: bool = False,
) -> dict:
    hits = {
        source: {
            "box": [8.0, 8.0, 48.0, 48.0],
            "score": 0.8,
            "cls": "person",
        }
        for source in support
    }
    return {
        "id": candidate_id,
        "clip_id": clip_id,
        "support": hits,
        "derived": {"fused": fused},
        "n_independent": len(support),
        "thr_used": {source: 0.3 for source in support},
        "calibrated": False,
    }


def _write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    return path


def _pairs(tmp_path: Path, rows: list[dict]) -> Path:
    for index, row in enumerate(rows):
        value = 60 + (index * 10) % 150
        _image(
            Path(row["vi_path"].replace("/in", str(tmp_path / "in"))),
            value=value,
        )
        _image(
            Path(row["ir_path"].replace("/in", str(tmp_path / "in"))),
            gray=True,
            value=value,
        )
    fixed = []
    for row in rows:
        row = dict(row)
        row["vi_path"] = row["vi_path"].replace("/in", str(tmp_path / "in"))
        row["ir_path"] = row["ir_path"].replace("/in", str(tmp_path / "in"))
        fixed.append(row)
    return _write_jsonl(tmp_path / "pairs.jsonl", fixed)


def test_report_consumes_real_candidates_and_emits_evidence(tmp_path: Path) -> None:
    pairs = _pairs(
        tmp_path,
        [
            _pair("clipA"),
            _pair("clipB", q_pair="degraded", reasons=["phase_shift"]),
            _pair("clipC", q_pair="reject", reasons=["missing_ir"]),
            _pair("clipD"),
        ],
    )
    candidates = _write_jsonl(
        tmp_path / "candidates.jsonl",
        [
            _candidate("clipA-1", "clipA", support=["vi", "ir"]),
            _candidate("clipB-1", "clipB", support=["ir"], fused=True),
            _candidate("clipC-1", "clipC", support=["vi"]),
        ],
    )

    outcome = run_report(pairs, candidates, tmp_path / "out", batch_id="B1")

    assert outcome.exit_code == 0
    payload = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert payload["batch_id"] == "B1"
    assert payload["counts"]["high"] == 1
    assert payload["counts"]["pending"] == 1
    assert len(payload["queue"]) == 2
    assert [alarm["level"] for alarm in payload["queue"]] == ["high", "pending"]
    assert payload["negative_evidence"] == 1
    assert payload["anomalies"] == [
        {"clip_id": "clipB", "reasons": ["phase_shift"], "paths": []},
        {"clip_id": "clipC", "reasons": ["missing_ir"], "paths": []},
    ]
    evidence = list((tmp_path / "out" / "evidence").glob("E*.png"))
    assert len(evidence) == 3
    assert (tmp_path / "out" / "report.md").is_file()


def test_report_is_deterministic_for_same_inputs(tmp_path: Path) -> None:
    pairs = _pairs(tmp_path, [_pair("clipA")])
    candidates = _write_jsonl(
        tmp_path / "candidates.jsonl",
        [_candidate("clipA-1", "clipA", support=["vi", "ir"])],
    )

    first = run_report(pairs, candidates, tmp_path / "out1", batch_id="B1")
    second = run_report(pairs, candidates, tmp_path / "out2", batch_id="B1")

    assert first.exit_code == second.exit_code == 0
    assert (tmp_path / "out1" / "report.json").read_bytes() == (
        tmp_path / "out2" / "report.json"
    ).read_bytes()


def test_missing_candidates_file_exits_2(tmp_path: Path) -> None:
    pairs = _pairs(tmp_path, [_pair("clipA")])

    outcome = run_report(pairs, tmp_path / "absent.jsonl", tmp_path / "out")

    assert outcome.exit_code == 2
    assert not (tmp_path / "out" / "report.json").exists()


def test_malformed_candidate_line_exits_1(tmp_path: Path) -> None:
    pairs = _pairs(tmp_path, [_pair("clipA")])
    candidates = tmp_path / "candidates.jsonl"
    candidates.write_text("{not json\n", encoding="utf-8")

    outcome = run_report(pairs, candidates, tmp_path / "out")

    assert outcome.exit_code == 1
    assert "invalid_input" in outcome.message
    assert not (tmp_path / "out" / "report.json").exists()


def test_candidate_without_pair_is_skipped_as_anomaly(tmp_path: Path) -> None:
    pairs = _pairs(tmp_path, [_pair("clipA")])
    candidates = _write_jsonl(
        tmp_path / "candidates.jsonl",
        [
            _candidate("clipA-1", "clipA", support=["vi", "ir"]),
            _candidate("ghost-1", "ghost", support=["vi"]),
        ],
    )

    outcome = run_report(pairs, candidates, tmp_path / "out")

    assert outcome.exit_code == 0
    payload = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert len(payload["queue"]) == 1
    assert any(
        anomaly["clip_id"] == "ghost"
        and "candidate_without_pair" in anomaly["reasons"]
        for anomaly in payload["anomalies"]
    )


def test_cli_writes_report(tmp_path: Path, capsys) -> None:
    pairs = _pairs(tmp_path, [_pair("clipA")])
    candidates = _write_jsonl(
        tmp_path / "candidates.jsonl",
        [_candidate("clipA-1", "clipA", support=["vi", "ir"])],
    )

    code = main(
        [
            "--pairs",
            str(pairs),
            "--candidates",
            str(candidates),
            "--out",
            str(tmp_path / "out"),
            "--batch-id",
            "B-cli",
        ]
    )

    assert code == 0
    assert (tmp_path / "out" / "report.json").is_file()
    assert "report" in capsys.readouterr().err.lower()


@pytest.mark.parametrize("budget", [1, 20])
def test_budget_keeps_all_graded_counts(tmp_path: Path, budget: int) -> None:
    pairs = _pairs(tmp_path, [_pair("clipA"), _pair("clipB")])
    candidates = _write_jsonl(
        tmp_path / "candidates.jsonl",
        [
            _candidate("clipA-1", "clipA", support=["vi", "ir"]),
            _candidate("clipB-1", "clipB", support=["vi", "ir"]),
        ],
    )

    outcome = run_report(
        pairs, candidates, tmp_path / "out", budget=budget
    )

    payload = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert outcome.exit_code == 0
    assert payload["counts"]["high"] == 2
    assert len(payload["queue"]) == 2  # 高风险必进队，不因预算截断


def test_deferred_count_matches_real_batch_shape(tmp_path: Path) -> None:
    """真实批次形状：高 6 / 中 25 / 待确认 19，预算 20 → 推迟 30。"""
    pairs = _pairs(tmp_path, [_pair(f"clip{index}") for index in range(50)])
    rows = [
        _candidate(f"high-{index}", f"clip{index}", support=["vi", "ir"])
        for index in range(6)
    ]
    rows += [
        _candidate(f"mid-{index}", f"clip{index}", support=["ir"], fused=True)
        for index in range(6, 31)
    ]
    rows += [
        _candidate(f"pending-{index}", f"clip{index}", support=["vi"])
        for index in range(31, 50)
    ]
    candidates = _write_jsonl(tmp_path / "candidates.jsonl", rows)

    outcome = run_report(pairs, candidates, tmp_path / "out", batch_id="B-real", budget=20)

    payload = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert outcome.exit_code == 0
    assert payload["counts"] == {"high": 6, "mid": 25, "pending": 19, "normal": 0}
    assert len(payload["queue"]) == 20
    assert payload["deferred_count"] == 30
    report_md = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "推迟：30 条" in report_md
