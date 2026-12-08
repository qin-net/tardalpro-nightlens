import json
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from nightlens.api import create_app
from nightlens.import_batch import import_batch, main
from nightlens.pipeline import run_report
from nightlens.store import BatchStore


def _image(path: Path, *, gray: bool = False, value: int = 80) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if gray:
        image = np.full((64, 64), value, dtype=np.uint8)
    else:
        image = np.zeros((64, 64, 3), dtype=np.uint8)
        image[:, :, 1] = value
    assert cv2.imwrite(str(path), image)


def _pair(tmp_path: Path, clip_id: str, *, q_pair: str = "ok", value: int = 60) -> dict:
    vi = tmp_path / "in" / f"{clip_id}_vi.png"
    ir = tmp_path / "in" / f"{clip_id}_ir.png"
    _image(vi, value=value)
    _image(ir, gray=True, value=value)
    return {
        "clip_id": clip_id,
        "q_pair": q_pair,
        "reasons": ["phase_shift"] if q_pair != "ok" else [],
        "ts": "2026-01-01T22:00:00",
        "vi_path": str(vi),
        "ir_path": str(ir),
    }


def _candidate(candidate_id: str, clip_id: str, support: list[str], fused: bool = False) -> dict:
    return {
        "id": candidate_id,
        "clip_id": clip_id,
        "support": {
            source: {"box": [8.0, 8.0, 48.0, 48.0], "score": 0.8, "cls": "person"}
            for source in support
        },
        "derived": {"fused": fused},
        "n_independent": len(support),
        "thr_used": {source: 0.3 for source in support},
        "calibrated": False,
    }


def _jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def _prepare(tmp_path: Path) -> tuple[Path, Path, Path, list[dict]]:
    pairs = _jsonl(
        tmp_path / "pairs.jsonl",
        [
            _pair(tmp_path, "clipA", value=60),
            _pair(tmp_path, "clipB", q_pair="degraded", value=70),
            _pair(tmp_path, "clipC", q_pair="reject", value=80),
        ],
    )
    candidates = _jsonl(
        tmp_path / "candidates.jsonl",
        [
            _candidate("clipA-1", "clipA", ["vi", "ir"]),
            _candidate("clipB-1", "clipB", ["ir"], fused=True),
            _candidate("clipC-1", "clipC", ["vi"]),
        ],
    )
    out_dir = tmp_path / "out"
    outcome = run_report(pairs, candidates, out_dir, batch_id="B1")
    assert outcome.exit_code == 0
    report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
    return pairs, candidates, out_dir, report["queue"]


def test_import_registers_batch_with_support_and_evidence(tmp_path: Path) -> None:
    pairs, candidates, out_dir, queue = _prepare(tmp_path)
    state = tmp_path / "state.db"

    outcome = import_batch(
        pairs, candidates, out_dir / "evidence", state, batch_id="B1"
    )

    assert outcome.exit_code == 0
    assert outcome.counts["high"] == 1
    assert outcome.counts["pending"] == 1
    store = BatchStore(state)
    summary = store.list_batches()[0]
    assert summary.batch_id == "B1"
    assert summary.counts["high"] == 1
    assert summary.counts["pending"] == 1
    detail = store.alarm_detail("B1", queue[0]["id"])
    candidate = detail.candidates[0]
    assert candidate["support"]["vi"]["box"] == [8.0, 8.0, 48.0, 48.0]
    assert candidate["support"]["vi"]["cls"] == "person"
    assert candidate["evidence"]["vi"].startswith("E")
    assert candidate["evidence"]["ir"] is None or candidate["evidence"]["ir"].startswith("E")


def test_imported_batch_is_served_by_web_api(tmp_path: Path) -> None:
    pairs, candidates, out_dir, queue = _prepare(tmp_path)
    state = tmp_path / "state.db"
    assert import_batch(
        pairs, candidates, out_dir / "evidence", state, batch_id="B1"
    ).exit_code == 0
    client = TestClient(create_app({"B1": out_dir / "evidence"}, BatchStore(state)))

    batches = client.get("/api/v1/batches").json()["batches"]
    report = client.get("/api/v1/batches/B1/report").json()
    alarm = client.get(f"/api/v1/batches/B1/alarms/{queue[0]['id']}").json()
    evidence = alarm["candidates"][0]["evidence"]["vi"]
    image = client.get(f"/api/v1/batches/B1/evidence/{evidence}")

    assert batches[0]["batch_id"] == "B1"
    assert batches[0]["graded"] is True
    assert report["counts"]["high"] == 1
    assert report["versions"] == [1]
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"


def test_missing_evidence_file_fails_before_registering(tmp_path: Path) -> None:
    pairs, candidates, out_dir, _ = _prepare(tmp_path)
    evidence_dir = out_dir / "evidence"
    next(evidence_dir.glob("E*.png")).unlink()
    state = tmp_path / "state.db"

    outcome = import_batch(pairs, candidates, evidence_dir, state, batch_id="B1")

    assert outcome.exit_code == 1
    assert "evidence_missing" in outcome.message
    assert BatchStore(state).list_batches() == ()


def test_duplicate_batch_is_rejected_without_overwrite(tmp_path: Path) -> None:
    pairs, candidates, out_dir, _ = _prepare(tmp_path)
    state = tmp_path / "state.db"
    assert import_batch(
        pairs, candidates, out_dir / "evidence", state, batch_id="B1"
    ).exit_code == 0

    second = import_batch(
        pairs, candidates, out_dir / "evidence", state, batch_id="B1"
    )

    assert second.exit_code == 1
    assert "batch_exists" in second.message
    assert len(BatchStore(state).list_batches()) == 1


def test_reject_pair_is_not_registered_as_candidate(tmp_path: Path) -> None:
    pairs, candidates, out_dir, _ = _prepare(tmp_path)
    state = tmp_path / "state.db"

    outcome = import_batch(
        pairs, candidates, out_dir / "evidence", state, batch_id="B1"
    )

    store = BatchStore(state)
    summary = store.list_batches()[0]
    assert outcome.exit_code == 0
    assert summary.counts["high"] == 1
    assert summary.counts["pending"] == 1
    assert store.reviews_for_batch("B1") == ()


def test_missing_candidates_file_exits_2(tmp_path: Path) -> None:
    pairs, _, out_dir, _ = _prepare(tmp_path)

    outcome = import_batch(
        pairs, tmp_path / "absent.jsonl", out_dir / "evidence", tmp_path / "state.db"
    )

    assert outcome.exit_code == 2


def test_cli_imports_batch(tmp_path: Path, capsys) -> None:
    pairs, candidates, out_dir, _ = _prepare(tmp_path)
    state = tmp_path / "state.db"

    code = main(
        [
            "--pairs",
            str(pairs),
            "--candidates",
            str(candidates),
            "--evidence-dir",
            str(out_dir / "evidence"),
            "--state",
            str(state),
            "--batch-id",
            "B-cli",
        ]
    )

    assert code == 0
    assert BatchStore(state).batch_exists("B-cli")
    assert "B-cli" in capsys.readouterr().err
