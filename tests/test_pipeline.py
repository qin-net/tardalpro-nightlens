import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from nightlens.associate import Box, Candidate, SupportHit, associate
from nightlens.checkpoint import write_json_atomic
from nightlens.crop import crop_candidate, save_crop
from nightlens.evidence import EvidenceStore
from nightlens.grade import DerivedCandidateError, grade
from nightlens.ingest import scan_pairs
from nightlens.pipeline import to_alarm, to_grade_candidate
from nightlens.qc import check_pair
from nightlens.rank import RankItem, rank
from nightlens.report import Anomaly, ReportData, render_report, write_report
from nightlens.vlm import run_vlm_stage


def _candidate(
    *,
    support: dict[str, SupportHit] | None = None,
    fused: bool = True,
    n_independent: int | None = None,
) -> Candidate:
    hits = support or {
        "vi": SupportHit((10, 10, 40, 40), 0.9, "person"),
        "ir": SupportHit((11, 11, 41, 41), 0.8, "person"),
    }
    return Candidate(
        id="clip-1",
        clip_id="clip",
        support=hits,
        derived={"fused": fused},
        n_independent=len(hits) if n_independent is None else n_independent,
        thr_used={"vi": 0.35, "ir": 0.3},
        calibrated=False,
    )


def test_to_grade_candidate_maps_independent_sources() -> None:
    converted = to_grade_candidate(_candidate(), q_pair="ok")

    assert converted.support == frozenset({"vi", "ir"})
    assert converted.derived_fused is True
    assert converted.n_independent == 2
    assert converted.q_pair == "ok"


def test_fused_is_not_a_source() -> None:
    converted = to_grade_candidate(
        _candidate(support={"ir": SupportHit((1, 1, 9, 9), 0.6, "person")}),
        q_pair="ok",
    )

    assert converted.support == frozenset({"ir"})
    assert converted.n_independent == 1


def test_vlm_and_evidence_are_carried_through() -> None:
    converted = to_grade_candidate(
        _candidate(),
        q_pair="ok",
        vlm="confirm",
        evidence_ids=("E1", "E2", "E1"),
    )

    assert converted.vlm == "confirm"
    assert converted.evidence_ids == ("E1", "E2")


def test_derived_without_independent_source_still_fails() -> None:
    candidate = _candidate(support={}, fused=True, n_independent=0)
    converted = to_grade_candidate(candidate, q_pair="ok")

    with pytest.raises(DerivedCandidateError):
        grade(converted)


def test_to_alarm_carries_rank_and_reasons() -> None:
    result = grade(to_grade_candidate(_candidate(), q_pair="ok", vlm="confirm"))
    assert result is not None

    alarm = to_alarm(result, rank=1)

    assert alarm.id == "AL-clip-1"
    assert alarm.level == "high"
    assert alarm.candidate_ids == ("clip-1",)
    assert alarm.rank == 1
    assert "double_source_matched" in alarm.reason_codes


def _write_pair(root: Path, camera: str, ts: str, seed: int) -> None:
    rng = np.random.default_rng(seed)
    vi = rng.integers(60, 200, (64, 64, 3), dtype=np.uint8)
    ir = cv2.cvtColor(vi, cv2.COLOR_BGR2GRAY)
    cv2.imwrite(str(root / f"{camera}_{ts}_vi.png"), vi)
    cv2.imwrite(str(root / f"{camera}_{ts}_ir.png"), ir)


def _rank_item(converted, result, candidate: Candidate) -> RankItem:
    area = max(
        (hit.box[2] - hit.box[0]) * (hit.box[3] - hit.box[1])
        for hit in candidate.support.values()
    )
    return RankItem(
        id=result.candidate_id,
        level=result.level,
        support=converted.support,
        box_area=float(area),
    )


def test_synthetic_batch_end_to_end(tmp_path: Path) -> None:
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    _write_pair(input_dir, "cam1", "20260101T220000", seed=1)
    _write_pair(input_dir, "cam2", "20260101T220001", seed=2)
    rng = np.random.default_rng(3)
    cv2.imwrite(
        str(input_dir / "cam3_20260101T220002_ir.png"),
        rng.integers(60, 200, (64, 64), dtype=np.uint8),
    )

    scan = scan_pairs(input_dir)
    assert len(scan.pairs) == 2
    assert len(scan.rejected) == 1

    crops_dir = tmp_path / "crops"
    store = EvidenceStore(crops_dir)
    graded = []
    crops_by_candidate = {}
    candidates_by_id = {}
    for pair in scan.pairs:
        qc = check_pair(pair.ir_path, pair.vi_path)
        assert qc.q_pair == "ok"
        ir = cv2.imread(str(pair.ir_path), cv2.IMREAD_UNCHANGED)
        vi = cv2.imread(str(pair.vi_path), cv2.IMREAD_UNCHANGED)
        assert ir is not None and vi is not None

        candidates = associate(
            [Box((10, 10, 40, 40), 0.9, "person", "vi")],
            [Box((11, 11, 41, 41), 0.8, "person", "ir")],
            [Box((10, 10, 41, 41), 0.7, "person", "fused")],
            clip_id=pair.clip_id,
        )
        assert len(candidates) == 1
        candidate = candidates[0]
        crops = crop_candidate(candidate, vi_image=vi, ir_image=ir)
        for crop in crops:
            save_crop(crop, crops_dir)
            store.resolve(crop.evidence_id)
        crops_by_candidate[candidate.id] = crops
        candidates_by_id[candidate.id] = candidate
        converted = to_grade_candidate(
            candidate,
            q_pair=qc.q_pair,
            evidence_ids=tuple(crop.evidence_id for crop in crops),
        )
        graded.append(converted)

    def client(image: np.ndarray, question: str) -> str:
        return "person"

    verified = run_vlm_stage(graded, crops_by_candidate, client)
    results = [grade(item) for item in verified]
    levels = [result.level for result in results if result]
    assert levels == ["high", "high"]

    ranked = rank(
        [
            _rank_item(converted, result, candidates_by_id[result.candidate_id])
            for converted, result in zip(verified, results)
            if result is not None
        ],
        budget=20,
    )
    assert len(ranked.queue) == 2

    by_id = {result.candidate_id: result for result in results if result is not None}
    alarms = tuple(
        to_alarm(by_id[item.id], rank=position)
        for position, item in enumerate(ranked.queue, start=1)
    )
    anomaly = Anomaly(
        clip_id=scan.rejected[0].clip_id,
        reasons=scan.rejected[0].reasons,
        paths=tuple(path.name for path in scan.rejected[0].paths),
    )
    data = ReportData(
        batch_id="B-e2e",
        alarms=alarms,
        anomalies=(anomaly,),
        manifest_ref="run-1",
        normal_count=0,
        negative_evidence=0,
    )
    bundle = render_report(data)
    json_path, md_path = write_report(bundle, tmp_path / "out")
    write_json_atomic(tmp_path / "out" / "manifest.json", {"status": "done"})

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["counts"]["high"] == 2
    assert payload["anomalies"][0]["reasons"] == ["missing_vi"]
    assert md_path is not None
    text = md_path.read_text(encoding="utf-8")
    assert "B-e2e" in text
    assert "missing_vi" in text
    assert "high" in text


def test_no_vlm_end_to_end_is_high_for_matched_double_source(tmp_path: Path) -> None:
    """关掉 VLM 也必须有高危：定级不再依赖大模型。"""

    candidate = _candidate()
    converted = to_grade_candidate(candidate, q_pair="ok")

    staged = run_vlm_stage((converted,), {}, None, enabled=False)

    assert staged[0].vlm == "not_run"
    result = grade(staged[0])
    assert result is not None
    assert result.rule == "R2"
    assert result.level == "high"
