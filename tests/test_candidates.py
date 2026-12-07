import json
from pathlib import Path

import pytest

from nightlens.associate import AssociateConfig, Box
from nightlens.candidates import build_candidates, main, run_candidates
from nightlens.detect import YoloXDetector


class _StubDetector:
    """测试替身：按源返回固定框，或按源抛错。"""

    name = "stub"
    available = True

    def __init__(
        self,
        boxes: dict[str, list[Box]] | None = None,
        *,
        fail_sources: tuple[str, ...] = (),
    ) -> None:
        self.boxes = boxes or {}
        self.fail_sources = set(fail_sources)
        self.calls: list[tuple[str, str, float]] = []

    def detect(self, image_path: Path, source: str, thr: float) -> list[Box]:
        self.calls.append((Path(image_path).name, source, thr))
        if source in self.fail_sources:
            raise RuntimeError(f"{source} detector down")
        return list(self.boxes.get(source, []))


def _box(source: str, x: float = 10.0, y: float = 10.0) -> Box:
    return Box(box=(x, y, x + 40, y + 50), score=0.9, cls="person", source=source)


def _pairs_file(tmp_path: Path, rows: list[dict]) -> Path:
    path = tmp_path / "pairs.jsonl"
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    return path


def _row(
    clip_id: str = "clipA",
    *,
    q_pair: str = "ok",
    evidence_id: str | None = None,
    fused: bool = True,
) -> dict:
    return {
        "clip_id": clip_id,
        "q_pair": q_pair,
        "vi_path": f"/in/{clip_id}_vi.png",
        "ir_path": f"/in/{clip_id}_ir.png",
        "fused": fused,
        "evidence_id": evidence_id,
    }


def _build(tmp_path: Path, detector: _StubDetector, rows: list[dict] | None = None):
    pairs = _pairs_file(tmp_path, rows or [_row()])
    return build_candidates(pairs, detector=detector)


def _evidence(tmp_path: Path, evidence_id: str) -> None:
    directory = tmp_path / "evidence"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{evidence_id}.png").write_bytes(b"fused")


def test_two_sources_make_one_candidate_with_fused_backfill(tmp_path: Path) -> None:
    detector = _StubDetector(
        {
            "vi": [_box("vi")],
            "ir": [_box("ir", 12.0, 11.0)],
            "fused": [_box("fused", 11.0, 10.0)],
        }
    )
    _evidence(tmp_path, "E1")

    build = _build(tmp_path, detector, [_row(evidence_id="E1")])

    assert len(build.candidates) == 1
    candidate = build.candidates[0]
    assert candidate.id == "clipA-1"
    assert candidate.n_independent == 2
    assert set(candidate.support) == {"vi", "ir"}
    assert candidate.derived == {"fused": True}
    assert [call[1] for call in detector.calls] == ["vi", "ir", "fused"]


def test_ir_only_is_kept_as_single_source(tmp_path: Path) -> None:
    detector = _StubDetector({"ir": [_box("ir")]})

    build = _build(tmp_path, detector)

    assert len(build.candidates) == 1
    assert build.candidates[0].n_independent == 1
    assert set(build.candidates[0].support) == {"ir"}


def test_fused_only_does_not_make_a_candidate(tmp_path: Path) -> None:
    detector = _StubDetector({"fused": [_box("fused")]})

    build = _build(tmp_path, detector)

    assert build.candidates == []


def test_reject_pair_is_skipped_without_detection(tmp_path: Path) -> None:
    detector = _StubDetector({"vi": [_box("vi")]})

    build = _build(tmp_path, detector, [_row(q_pair="reject")])

    assert build.candidates == []
    assert detector.calls == []
    assert build.skipped == [{"clip_id": "clipA", "reason": "q_pair_reject"}]


def test_missing_fused_evidence_still_runs_two_sources(tmp_path: Path) -> None:
    detector = _StubDetector({"vi": [_box("vi")], "ir": [_box("ir")]})

    build = _build(tmp_path, detector, [_row(evidence_id=None)])

    assert [call[1] for call in detector.calls] == ["vi", "ir"]
    assert build.candidates[0].n_independent == 2


def test_source_error_degrades_to_other_source(tmp_path: Path) -> None:
    detector = _StubDetector(
        {"ir": [_box("ir")]}, fail_sources=("vi",)
    )

    build = _build(tmp_path, detector)

    assert build.candidates[0].n_independent == 1
    assert build.source_errors == {"vi": 1}
    assert build.skipped == [{"clip_id": "clipA", "reason": "source_error:vi"}]


def test_calibration_thresholds_are_passed_and_recorded(tmp_path: Path) -> None:
    detector = _StubDetector({"vi": [_box("vi")], "ir": [_box("ir")]})
    config = AssociateConfig(vi_thr=0.5, ir_thr=0.4, calibrated=True)

    build = build_candidates(
        _pairs_file(tmp_path, [_row()]), detector=detector, config=config
    )

    assert [call[2] for call in detector.calls] == [0.5, 0.4]
    assert build.candidates[0].thr_used == {"vi": 0.5, "ir": 0.4}
    assert build.candidates[0].calibrated is True
    assert build.calibrated is True


def test_unavailable_detector_exits_3_without_output(tmp_path: Path) -> None:
    pairs = _pairs_file(tmp_path, [_row()])
    detector = YoloXDetector(weights_path=tmp_path / "absent.pth")

    outcome = run_candidates(pairs, tmp_path / "out", detector=detector)

    assert outcome.exit_code == 3
    assert "detector_unavailable" in outcome.message
    assert not (tmp_path / "out" / "candidates.jsonl").exists()


def test_written_jsonl_matches_candidate_contract(tmp_path: Path) -> None:
    detector = _StubDetector(
        {
            "vi": [_box("vi")],
            "ir": [_box("ir", 12.0, 11.0)],
            "fused": [_box("fused", 11.0, 10.0)],
        }
    )
    _evidence(tmp_path, "E1")
    pairs = _pairs_file(tmp_path, [_row(evidence_id="E1")])

    outcome = run_candidates(pairs, tmp_path / "out", detector=detector)

    assert outcome.exit_code == 0
    rows = [
        json.loads(line)
        for line in (tmp_path / "out" / "candidates.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(rows) == 1
    assert rows[0]["clip_id"] == "clipA"
    assert rows[0]["n_independent"] == 2
    assert set(rows[0]["support"]) == {"vi", "ir"}
    assert rows[0]["support"]["vi"]["box"] == [10.0, 10.0, 50.0, 60.0]
    assert rows[0]["derived"] == {"fused": True}
    assert rows[0]["calibrated"] is False


def test_cli_reports_detector_unavailable(tmp_path: Path, capsys) -> None:
    pairs = _pairs_file(tmp_path, [_row()])

    code = main(
        [
            "--pairs",
            str(pairs),
            "--out",
            str(tmp_path / "out"),
            "--weights",
            str(tmp_path / "absent.pth"),
        ]
    )

    assert code == 3
    assert "detector_unavailable" in capsys.readouterr().err


def test_malformed_pairs_line_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "pairs.jsonl"
    path.write_text("{not json\n", encoding="utf-8")

    with pytest.raises(ValueError):
        build_candidates(path, detector=_StubDetector())
