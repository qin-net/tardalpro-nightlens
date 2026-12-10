import pytest

from nightlens.report import Anomaly
from nightlens.review import InvalidVerdictError
from nightlens.store import (
    AlarmNotFound,
    BatchNotFound,
    BatchStore,
    CandidateRecord,
    ReportNotFound,
)


def _candidate(
    candidate_id: str,
    support: tuple[str, ...],
    *,
    q_pair: str = "ok",
    vlm: str = "not_run",
    fused: bool = False,
    area: float = 1.0,
    ts: str = "20261121T234000",
    boxes: dict[str, list[float]] | None = None,
) -> CandidateRecord:
    default_box = [0.0, 0.0, 10.0, 10.0]
    support_meta = {
        source: {"box": (boxes or {}).get(source, default_box), "score": 0.8, "cls": "person"}
        for source in ("vi", "ir")
        if source in support
    }
    return CandidateRecord(
        id=candidate_id,
        support=support,
        q_pair=q_pair,
        derived_fused=fused,
        n_independent=len(support),
        vlm=vlm,
        evidence_ids=(f"E{candidate_id}",),
        box_area=area,
        ts=ts,
        support_meta=support_meta,
    )


def _store(tmp_path, candidates) -> BatchStore:
    store = BatchStore(tmp_path / "state.db")
    store.create_batch(
        "B1",
        candidates,
        anomalies=(Anomaly("camX", ("missing_vi",)),),
        manifest_ref="runs/1",
    )
    return store


def test_grade_counts_all_levels_and_excludes_reject(tmp_path) -> None:
    store = _store(
        tmp_path,
        [
            _candidate("c1", ("vi", "ir"), vlm="confirm"),
            _candidate("c2", ("vi", "ir")),
            _candidate("c3", ("ir",), vlm="confirm"),
            _candidate("c4", ("ir",)),
            _candidate("c5", ("vi",), q_pair="reject"),
        ],
    )

    summary = store.grade("B1")

    assert summary.counts == {"high": 2, "mid": 1, "pending": 1, "normal": 0}
    assert [card.level for card in summary.queue] == ["high", "high", "mid", "pending"]
    assert [card.id for card in summary.queue] == ["AL-c1", "AL-c2", "AL-c3", "AL-c4"]
    report = store.report("B1")
    assert report["version"] == 1
    assert report["counts"] == summary.counts
    assert len(report["queue"]) == 4
    assert report["anomalies"] == [
        {"clip_id": "camX", "reasons": ["missing_vi"], "paths": []}
    ]
    assert report["manifest_ref"] == "runs/1"


def test_deferred_candidates_still_counted_in_report(tmp_path) -> None:
    store = _store(
        tmp_path,
        [
            _candidate("c1", ("ir",), fused=True, area=2.0),
            _candidate("c2", ("ir",), fused=True, area=1.0),
        ],
    )

    summary = store.grade("B1", budget=1)

    assert len(summary.queue) == 1
    assert summary.over_budget is False
    report = store.report("B1")
    assert report["counts"]["mid"] == 2
    assert len(report["queue"]) == 1
    assert report["deferred_count"] == 1


def test_oversized_high_queue_reports_budget_suggestion(tmp_path) -> None:
    store = _store(
        tmp_path,
        [_candidate(f"c{index}", ("vi", "ir")) for index in range(3)],
    )

    summary = store.grade("B1", budget=2)

    assert len(summary.queue) == 3
    assert summary.over_budget is True
    assert summary.suggestion == "今晚超预算，建议优先 c0/c1/c2"
    report = store.report("B1")
    assert report["over_budget"] is True
    assert report["review_budget"] == 2
    assert report["suggestion"] == "今晚超预算，建议优先 c0/c1/c2"


def test_review_regrades_and_versions_report(tmp_path) -> None:
    store = _store(tmp_path, [_candidate("c1", ("ir",))])
    store.grade("B1")
    assert store.report("B1")["counts"]["pending"] == 1

    outcome = store.review("AL-c1", "reject", reviewer="ops")

    assert outcome.level_after == "normal"
    assert outcome.report_version == 2
    assert store.report("B1")["version"] == 2
    assert store.report("B1")["counts"] == {
        "high": 0,
        "mid": 0,
        "pending": 0,
        "normal": 1,
    }
    assert store.report("B1", version=1)["counts"]["pending"] == 1


def test_last_review_wins_and_history_is_kept(tmp_path) -> None:
    store = _store(tmp_path, [_candidate("c1", ("ir",))])
    store.grade("B1")

    first = store.review("AL-c1", "confirm", reviewer="ops")
    second = store.review("AL-c1", "reject", reviewer="ops")

    assert (first.report_version, first.level_after) == (2, "mid")
    assert (second.report_version, second.level_after) == (3, "normal")
    history = store.reviews_for_alarm("AL-c1")
    assert [review.verdict for review in history] == ["confirm", "reject"]


def test_invalid_verdict_does_not_write_or_version(tmp_path) -> None:
    store = _store(tmp_path, [_candidate("c1", ("ir",))])
    store.grade("B1")

    with pytest.raises(InvalidVerdictError):
        store.review("AL-c1", "maybe", reviewer="ops")

    assert store.reviews_for_alarm("AL-c1") == ()
    assert store.report("B1")["version"] == 1


def test_unknown_batch_alarm_and_report(tmp_path) -> None:
    store = _store(tmp_path, [_candidate("c1", ("ir",))])

    with pytest.raises(BatchNotFound):
        store.grade("missing")
    with pytest.raises(ReportNotFound):
        store.report("B1")
    with pytest.raises(ReportNotFound):
        store.report("B1", version=9)
    store.grade("B1")
    with pytest.raises(AlarmNotFound):
        store.review("AL-missing", "confirm")


def test_grade_is_deterministic_on_rerun(tmp_path) -> None:
    store = _store(
        tmp_path,
        [
            _candidate("c1", ("vi", "ir")),
            _candidate("c2", ("ir",), vlm="confirm"),
        ],
    )

    first = store.grade("B1")
    second = store.grade("B1")

    assert first.counts == second.counts
    assert [(card.id, card.level) for card in first.queue] == [
        (card.id, card.level) for card in second.queue
    ]
    assert store.report("B1")["version"] == 1


def test_list_batches_reports_graded_state_and_latest_version(tmp_path) -> None:
    store = _store(tmp_path, [_candidate("c1", ("ir",))])

    before = store.list_batches()

    assert [batch.batch_id for batch in before] == ["B1"]
    assert before[0].graded is False
    assert before[0].latest_version is None
    assert before[0].counts == {"high": 0, "mid": 0, "pending": 0, "normal": 0}

    store.grade("B1")
    after_grade = store.list_batches()[0]
    assert after_grade.graded is True
    assert after_grade.latest_version == 1
    assert after_grade.counts["pending"] == 1

    store.review("AL-c1", "reject", reviewer="ops")
    after_review = store.list_batches()[0]
    assert after_review.latest_version == 2
    assert after_review.counts["normal"] == 1


def test_list_batches_sorts_by_created_at_then_id_desc(tmp_path) -> None:
    store = _store(tmp_path, [_candidate("c1", ("ir",))])
    store.create_batch("B0", [])
    store.create_batch("B2", [])

    assert [batch.batch_id for batch in store.list_batches()] == ["B2", "B1", "B0"]


def test_alarm_detail_groups_support_and_evidence(tmp_path) -> None:
    record = CandidateRecord(
        id="c1",
        support=("vi", "ir"),
        n_independent=2,
        vlm="confirm",
        evidence_ids=("Evi", "Eir", "Ecrop"),
        evidence_meta={"vi": "Evi", "ir": "Eir", "crop": "Ecrop"},
        support_meta={
            "vi": {"box": [10.0, 20.0, 30.0, 40.0], "score": 0.9, "cls": "person"},
            "ir": {"box": [11.0, 21.0, 31.0, 41.0], "score": 0.8, "cls": "person"},
        },
    )
    store = _store(tmp_path, [record])
    store.grade("B1")

    detail = store.alarm_detail("B1", "AL-c1")

    assert detail.alarm["id"] == "AL-c1"
    assert detail.alarm["batch_id"] == "B1"
    assert detail.alarm["level"] == "high"
    assert detail.alarm["candidate_ids"] == ["c1"]
    assert detail.alarm["reason_codes"] == ["double_source_matched"]
    candidate = detail.candidates[0]
    assert candidate["candidate_id"] == "c1"
    assert candidate["derived"] == {"fused": False}
    assert candidate["vlm"] == {"status": "confirm"}
    assert candidate["evidence"] == {"vi": "Evi", "ir": "Eir", "crop": "Ecrop"}
    assert candidate["support"]["vi"]["box"] == [10.0, 20.0, 30.0, 40.0]
    assert candidate["support"]["ir"]["cls"] == "person"


def test_alarm_detail_missing_evidence_and_support_are_null(tmp_path) -> None:
    store = _store(
        tmp_path,
        [CandidateRecord(id="c1", support=("ir",), n_independent=1)],
    )
    store.grade("B1")

    candidate = store.alarm_detail("B1", "AL-c1").candidates[0]

    assert candidate["evidence"] == {"vi": None, "ir": None, "crop": None}
    assert candidate["support"] == {"vi": None, "ir": None}


def test_alarm_detail_unknown_batch_or_alarm(tmp_path) -> None:
    store = _store(tmp_path, [_candidate("c1", ("ir",))])
    store.grade("B1")

    with pytest.raises(BatchNotFound):
        store.alarm_detail("missing", "AL-c1")
    with pytest.raises(AlarmNotFound):
        store.alarm_detail("B1", "AL-missing")


def test_batch_reviews_include_version_and_history(tmp_path) -> None:
    store = _store(tmp_path, [_candidate("c1", ("ir",))])
    store.grade("B1")
    store.review("AL-c1", "confirm", note="first", reviewer="ops")
    store.review("AL-c1", "reject", note="second", reviewer="ops")

    entries = store.reviews_for_batch("B1")

    assert [entry.verdict for entry in entries] == ["confirm", "reject"]
    assert [entry.report_version for entry in entries] == [2, 3]
    assert entries[0].note == "first"
    assert [review.report_version for review in store.reviews_for_alarm("AL-c1")] == [
        2,
        3,
    ]
    with pytest.raises(BatchNotFound):
        store.reviews_for_batch("missing")
