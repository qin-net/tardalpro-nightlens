"""NL-13 三种降级的可复现演示：关 VLM、关融合、中途失败续跑。"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from nightlens.batch import run_batch
from nightlens.checkpoint import append_jsonl
from nightlens.grade import GradeCandidate, grade
from nightlens.pipeline import to_alarm
from nightlens.qc import check_pair
from nightlens.rank import RankItem, rank
from nightlens.report import Anomaly, ReportData, render_report
from nightlens.vlm import run_vlm_stage


def _image(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    image = rng.integers(40, 220, size=(64, 64), dtype=np.uint8)
    path = directory / name
    cv2.imwrite(str(path), image)
    return path


def _pair(directory: Path, clip: str) -> None:
    _image(directory, f"{clip}_ir.png")
    _image(directory, f"{clip}_vi.png")


def _records(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_fusion_off_still_grades_and_renders_report(tmp_path: Path) -> None:
    input_dir = tmp_path / "in"
    _pair(input_dir, "camA_20261121T234000")
    _pair(input_dir, "camB_20261121T234100")

    outcome = run_batch(input_dir, tmp_path / "out", scan_only=True)
    assert outcome.exit_code == 1
    assert outcome.status == "partial"

    candidates = []
    for record in _records(tmp_path / "out" / "pairs.jsonl"):
        quality = check_pair(Path(record["ir_path"]), Path(record["vi_path"]))
        assert quality.q_pair == "ok"
        # 关融合：没有 derived 命中，只有 VI/IR 两个独立源。
        candidates.append(
            GradeCandidate(
                id=record["clip_id"],
                q_pair=quality.q_pair,
                support=frozenset({"vi", "ir"}),
                derived_fused=False,
                n_independent=2,
                vlm="not_run",
            )
        )

    results = [result for candidate in candidates if (result := grade(candidate))]
    assert [result.level for result in results] == ["mid", "mid"]
    assert [result.rule for result in results] == ["R3", "R3"]

    alarms = tuple(to_alarm(result, rank=index) for index, result in enumerate(results, 1))
    assert all(alarm.evidence_ids == () for alarm in alarms)
    report = render_report(
        ReportData(batch_id="B", alarms=alarms, anomalies=(Anomaly(None, ("missing_vi",)),))
    )
    payload = json.loads(report.json_text)
    assert payload["counts"]["mid"] == 2
    assert report.status == "done"
    assert report.markdown_text is not None


def test_vlm_off_keeps_rule_level_and_marks_not_run() -> None:
    candidates = (
        GradeCandidate(
            id="c1",
            support=frozenset({"vi", "ir"}),
            n_independent=2,
            vlm="confirm",
        ),
        GradeCandidate(
            id="c2",
            support=frozenset({"ir"}),
            n_independent=1,
            vlm="confirm",
            derived_fused=True,
        ),
    )

    degraded = run_vlm_stage(candidates, {}, client=None, enabled=False)

    assert [candidate.vlm for candidate in degraded] == ["not_run", "not_run"]
    assert grade(degraded[0]).level == "mid"  # R3
    assert grade(degraded[1]).level == "mid"  # R5


def test_truncated_pairs_tail_is_repaired_and_run_completes(tmp_path: Path) -> None:
    input_dir = tmp_path / "in"
    _pair(input_dir, "camA_20261121T234000")
    _pair(input_dir, "camB_20261121T234100")
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    append_jsonl(
        out_dir / "pairs.jsonl",
        {"clip_id": "camA_20261121T234000", "q_pair": "ok"},
    )
    with (out_dir / "pairs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"clip_id": "camB_20261121T234100", "q_pair":')

    outcome = run_batch(input_dir, out_dir, scan_only=True)

    assert outcome.exit_code == 1
    assert outcome.pairs_written == 1  # camA 已续跑跳过，只补 camB
    records = _records(out_dir / "pairs.jsonl")
    assert [record["clip_id"] for record in records] == [
        "camA_20261121T234000",
        "camB_20261121T234100",
    ]
    assert all(record["q_pair"] == "ok" for record in records)


def test_rank_budget_still_applies_without_fusion() -> None:
    items = [
        RankItem(id="c1", level="high", support=frozenset({"ir"})),
        RankItem(id="c2", level="mid", support=frozenset({"vi", "ir"})),
    ]

    result = rank(items, budget=1)

    assert [item.id for item in result.queue] == ["c1"]
