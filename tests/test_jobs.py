import pytest

from nightlens.jobs import JobNotFound, JobStore, NoItems


def _items():
    return [
        ("cam_1", "check_pair", {"vi": "cam_1_vi.png", "ir": "cam_1_ir.png"}),
        ("cam_1", "fuse", {}),
    ]


def _store(tmp_path, items=None) -> JobStore:
    store = JobStore(tmp_path / "jobs.db")
    if items is not None:
        _create(store, items)
    return store


def _create(store: JobStore, items=None, **kwargs):
    return store.create_job(
        "B1",
        "/input",
        items if items is not None else _items(),
        config={"max_attempts": 2},
        job_id="J1",
        created_at="2026-12-07T10:00:00+00:00",
        **kwargs,
    )


def test_create_and_read_job(tmp_path) -> None:
    store = _store(tmp_path)

    job = _create(store)

    assert job.job_id == "J1"
    assert job.batch_id == "B1"
    assert job.input_dir == "/input"
    assert job.config == {"max_attempts": 2}
    assert job.status == "queued"
    assert job.created_at == "2026-12-07T10:00:00+00:00"
    assert store.get_job("J1") == job
    items = store.items("J1")
    assert [(item.clip_id, item.node, item.status, item.attempt) for item in items] == [
        ("cam_1", "check_pair", "pending", 0),
        ("cam_1", "fuse", "pending", 0),
    ]
    assert store.list_jobs() == (job,)


def test_create_requires_at_least_one_item(tmp_path) -> None:
    store = _store(tmp_path)

    with pytest.raises(NoItems):
        store.create_job("B1", "/input", [], job_id="J1")


def test_unknown_job_raises(tmp_path) -> None:
    store = _store(tmp_path)

    with pytest.raises(JobNotFound):
        store.get_job("J9")
    with pytest.raises(JobNotFound):
        store.items("J9")


def test_claim_increments_attempt_and_marks_job_running(tmp_path) -> None:
    store = _store(tmp_path)
    _create(store)

    first = store.claim_item("J1", max_attempts=2)

    assert first is not None
    assert (first.clip_id, first.node, first.attempt) == ("cam_1", "check_pair", 1)
    assert store.get_job("J1").status == "running"

    store.finish_item(first.item_id, status="ok", max_attempts=2)
    second = store.claim_item("J1", max_attempts=2)

    assert second is not None
    assert (second.node, second.attempt) == ("fuse", 1)

    store.finish_item(second.item_id, status="ok", max_attempts=2)
    assert store.claim_item("J1", max_attempts=2) is None


def test_failed_item_retries_then_stays_failed(tmp_path) -> None:
    store = _store(tmp_path)
    _create(store, [("cam_1", "check_pair", {})])

    first = store.claim_item("J1", max_attempts=2)
    store.finish_item(
        first.item_id, status="failed", error="boom", max_attempts=2
    )
    retry = store.items("J1")[0]
    assert (retry.status, retry.attempt, retry.error) == ("pending", 1, "boom")

    second = store.claim_item("J1", max_attempts=2)
    assert second.attempt == 2
    store.finish_item(
        second.item_id, status="failed", error="boom again", max_attempts=2
    )

    final = store.items("J1")[0]
    assert (final.status, final.attempt, final.error) == ("failed", 2, "boom again")
    assert store.finalize("J1") == "failed"


def test_finalize_partial_done_and_all_failed(tmp_path) -> None:
    store = _store(tmp_path)
    _create(store)

    first = store.claim_item("J1", max_attempts=2)
    store.finish_item(first.item_id, status="ok", max_attempts=2)
    second = store.claim_item("J1", max_attempts=2)
    store.finish_item(second.item_id, status="failed", error="x", max_attempts=1)

    assert store.finalize("J1") == "partial"
    assert store.get_job("J1").finished_at is not None

    other = store.create_job("B1", "/input", [("c2", "n", {})], job_id="J2")
    assert other.status == "queued"
    item = store.claim_item("J2", max_attempts=1)
    store.finish_item(item.item_id, status="failed", error="x", max_attempts=1)
    assert store.finalize("J2") == "failed"


def test_skipped_and_degraded_still_done(tmp_path) -> None:
    store = _store(
        tmp_path,
        [
            ("c1", "a", {}),
            ("c2", "b", {}),
            ("c3", "c", {}),
        ],
    )

    for status in ("ok", "degraded", "skipped"):
        item = store.claim_item("J1", max_attempts=2)
        store.finish_item(item.item_id, status=status, max_attempts=2)

    assert store.finalize("J1") == "done"
    progress = store.progress("J1")
    assert (progress.total, progress.ok, progress.degraded, progress.skipped) == (
        3,
        1,
        1,
        1,
    )
    assert progress.failed == 0
    assert progress.pending == 0
    assert progress.percent == 100


def test_progress_uses_statuses_not_errors(tmp_path) -> None:
    store = _store(tmp_path)
    _create(store)

    first = store.claim_item("J1", max_attempts=2)
    store.finish_item(first.item_id, status="ok", max_attempts=2)

    progress = store.progress("J1")

    assert (progress.total, progress.completed, progress.percent) == (2, 1, 50)
    assert progress.pending == 1


def test_evidence_ids_round_trip(tmp_path) -> None:
    store = _store(tmp_path, [("c1", "n", {"k": "v"})])
    item = store.claim_item("J1", max_attempts=2)

    store.finish_item(
        item.item_id,
        status="ok",
        evidence_ids=("Eaaa", "Ebbb"),
        max_attempts=2,
    )

    stored = store.items("J1")[0]
    assert stored.evidence_ids == ("Eaaa", "Ebbb")
    assert stored.payload == {"k": "v"}


def test_recover_resets_only_running_jobs(tmp_path) -> None:
    store = _store(tmp_path)
    _create(store)
    store.claim_item("J1", max_attempts=2)
    done = store.create_job("B1", "/input", [("c2", "n", {})], job_id="J2")
    finished = store.claim_item("J2", max_attempts=2)
    store.finish_item(finished.item_id, status="ok", max_attempts=2)
    store.finalize("J2")

    assert store.recover() == 1
    assert store.get_job("J1").status == "queued"
    assert store.get_job("J1").started_at is None
    assert store.get_job("J2").status == "done"
    assert done.job_id == "J2"
