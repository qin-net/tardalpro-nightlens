from pathlib import Path

import pytest

from nightlens.jobs import JobStore
from nightlens.worker import (
    ItemContext,
    JobBusy,
    ToolRegistry,
    ToolResult,
    Worker,
    check_pair,
)


def _store(tmp_path: Path, items, *, input_dir: Path | None = None) -> JobStore:
    store = JobStore(tmp_path / "jobs.db")
    store.create_job(
        "B1",
        str(input_dir or tmp_path),
        items,
        config={},
        job_id="J1",
    )
    return store


def _pair(tmp_path: Path, clip: str = "cam_1") -> dict[str, str]:
    vi = tmp_path / f"{clip}_vi.png"
    ir = tmp_path / f"{clip}_ir.png"
    vi.write_bytes(b"vi")
    ir.write_bytes(b"ir")
    return {"vi": vi.name, "ir": ir.name}


def _registry(**tools) -> ToolRegistry:
    return ToolRegistry(tools)


def test_all_items_ok_finishes_done_and_progress_100(tmp_path) -> None:
    store = _store(
        tmp_path,
        [("c1", "n", {}), ("c2", "n", {})],
    )
    worker = Worker(store, _registry(n=lambda ctx: ToolResult("ok")))

    result = worker.run("J1")

    assert result.status == "done"
    assert result.progress.percent == 100
    assert [item.attempt for item in store.items("J1")] == [1, 1]


def test_flaky_tool_succeeds_on_retry(tmp_path) -> None:
    calls = []

    def flaky(context: ItemContext) -> ToolResult:
        calls.append(context.item.attempt)
        if len(calls) == 1:
            return ToolResult("failed", error="transient")
        return ToolResult("ok")

    store = _store(tmp_path, [("c1", "flaky", {})])
    worker = Worker(store, _registry(flaky=flaky), max_attempts=2)

    result = worker.run("J1")

    assert calls == [1, 2]
    assert result.status == "done"
    assert store.items("J1")[0].attempt == 2


def test_item_failure_does_not_sink_other_items(tmp_path) -> None:
    def broken(context: ItemContext) -> ToolResult:
        return ToolResult("failed", error="boom")

    store = _store(tmp_path, [("c1", "broken", {}), ("c2", "good", {})])
    worker = Worker(store, _registry(broken=broken, good=lambda ctx: ToolResult("ok")))

    result = worker.run("J1")

    assert result.status == "partial"
    items = {item.clip_id: item for item in store.items("J1")}
    assert items["c1"].status == "failed"
    assert items["c1"].attempt == 2
    assert items["c1"].error == "boom"
    assert items["c2"].status == "ok"


def test_all_failed_is_failed(tmp_path) -> None:
    store = _store(tmp_path, [("c1", "n", {})])
    worker = Worker(store, _registry(n=lambda ctx: ToolResult("failed", error="x")))

    assert worker.run("J1").status == "failed"


def test_skipped_and_degraded_count_as_done(tmp_path) -> None:
    store = _store(tmp_path, [("c1", "a", {}), ("c2", "b", {})])
    worker = Worker(
        store,
        _registry(
            a=lambda ctx: ToolResult("skipped"),
            b=lambda ctx: ToolResult("degraded", evidence_ids=("E1",)),
        ),
    )

    result = worker.run("J1")

    assert result.status == "done"
    assert result.progress.degraded == 1
    assert result.progress.skipped == 1


def test_missing_tool_is_explicit_failure(tmp_path) -> None:
    store = _store(tmp_path, [("c1", "unknown", {}), ("c2", "good", {})])
    worker = Worker(store, _registry(good=lambda ctx: ToolResult("ok")))

    result = worker.run("J1")

    assert result.status == "partial"
    items = {item.clip_id: item for item in store.items("J1")}
    assert items["c1"].status == "failed"
    assert "tool_unavailable" in (items["c1"].error or "")
    assert items["c2"].status == "ok"


def test_tool_exception_becomes_failed_item(tmp_path) -> None:
    def explode(context: ItemContext) -> ToolResult:
        raise RuntimeError("kaboom")

    store = _store(tmp_path, [("c1", "explode", {})])
    worker = Worker(store, _registry(explode=explode), max_attempts=1)

    result = worker.run("J1")

    assert result.status == "failed"
    assert store.items("J1")[0].error == "RuntimeError: kaboom"


def test_exception_item_retries_without_sinking_batch(tmp_path) -> None:
    def explode(context: ItemContext) -> ToolResult:
        raise RuntimeError("kaboom")

    store = _store(tmp_path, [("c1", "explode", {}), ("c2", "good", {})])
    worker = Worker(
        store, _registry(explode=explode, good=lambda ctx: ToolResult("ok"))
    )

    result = worker.run("J1")

    assert result.status == "partial"
    items = {item.clip_id: item for item in store.items("J1")}
    assert (items["c1"].status, items["c1"].attempt) == ("failed", 2)
    assert items["c1"].error == "RuntimeError: kaboom"
    assert items["c2"].status == "ok"


def test_running_job_is_busy(tmp_path) -> None:
    store = _store(tmp_path, [("c1", "n", {})])
    store.mark_running("J1")
    worker = Worker(store, _registry(n=lambda ctx: ToolResult("ok")))

    with pytest.raises(JobBusy):
        worker.run("J1")


def test_start_recovers_running_jobs_and_reruns_only_pending(tmp_path) -> None:
    calls = []

    def count(context: ItemContext) -> ToolResult:
        calls.append(context.item.clip_id)
        return ToolResult("ok")

    store = _store(tmp_path, [("c1", "n", {}), ("c2", "n", {})])
    first = store.claim_item("J1", max_attempts=2)
    store.finish_item(first.item_id, status="ok", max_attempts=2)
    # 模拟进程在第二条执行前崩溃：job 仍是 running，item 仍是 pending。
    store.claim_item("J1", max_attempts=2)

    worker = Worker(store, _registry(n=count))
    assert worker.start() == 1
    result = worker.run("J1")

    assert result.status == "done"
    assert calls == ["c2"]
    items = {item.clip_id: item for item in store.items("J1")}
    assert items["c1"].attempt == 1
    assert items["c2"].attempt == 2


def test_check_pair_resolves_relative_paths(tmp_path) -> None:
    payload = _pair(tmp_path)
    store = _store(tmp_path, [("cam_1", "check_pair", payload)])
    worker = Worker(store, ToolRegistry({"check_pair": check_pair}))

    assert worker.run("J1").status == "done"


def test_check_pair_reports_missing_side(tmp_path) -> None:
    payload = _pair(tmp_path)
    payload["ir"] = "missing_ir.png"
    store = _store(tmp_path, [("cam_1", "check_pair", payload)])
    worker = Worker(
        store, ToolRegistry({"check_pair": check_pair}), max_attempts=1
    )

    assert worker.run("J1").status == "failed"
    assert "ir_not_found" in (store.items("J1")[0].error or "")
