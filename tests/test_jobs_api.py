from pathlib import Path

from fastapi.testclient import TestClient

from nightlens.api import create_app
from nightlens.jobs import JobStore
from nightlens.store import BatchStore


def _input_dir(tmp_path: Path) -> Path:
    root = tmp_path / "input"
    root.mkdir()
    (root / "cam_1_20260101T000000_vi.png").write_bytes(b"vi")
    (root / "cam_1_20260101T000000_ir.png").write_bytes(b"ir")
    return root


def _client(tmp_path: Path) -> tuple[TestClient, JobStore, Path]:
    input_dir = _input_dir(tmp_path)
    batches = BatchStore(tmp_path / "state.db")
    batches.create_batch("B1", [])
    jobs = JobStore(tmp_path / "state.db")
    return TestClient(create_app({}, batches, job_store=jobs)), jobs, input_dir


def _create(client: TestClient, input_dir: Path, **overrides) -> dict:
    body = {
        "batch_id": "B1",
        "input_dir": str(input_dir),
        "nodes": ["check_pair"],
        "max_attempts": 2,
    }
    body.update(overrides)
    response = client.post("/api/v1/jobs", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_create_list_detail_and_items(tmp_path: Path) -> None:
    client, _, input_dir = _client(tmp_path)

    created = _create(client, input_dir)

    job_id = created["job_id"]
    assert created["status"] == "queued"
    assert len(created["items"]) == 1
    assert created["items"][0]["node"] == "check_pair"
    assert created["items"][0]["attempt"] == 0

    listing = client.get("/api/v1/jobs").json()
    assert isinstance(listing, list)
    assert listing[0]["job_id"] == job_id
    assert listing[0]["progress"]["percent"] == 0

    detail = client.get(f"/api/v1/jobs/{job_id}").json()
    assert detail["job_id"] == job_id
    assert detail["counts"]["pending"] == 1
    assert detail["progress"]["total"] == 1

    items = client.get(f"/api/v1/jobs/{job_id}/items").json()
    assert [item["clip_id"] for item in items] == ["cam_1_20260101T000000"]


def test_create_rejects_unknown_batch_empty_dir_and_bad_node(tmp_path: Path) -> None:
    client, _, input_dir = _client(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()

    unknown_batch = client.post(
        "/api/v1/jobs", json={"batch_id": "missing", "input_dir": str(input_dir)}
    )
    no_pairs = client.post(
        "/api/v1/jobs", json={"batch_id": "B1", "input_dir": str(empty)}
    )
    bad_node = client.post(
        "/api/v1/jobs",
        json={
            "batch_id": "B1",
            "input_dir": str(input_dir),
            "nodes": ["check_pair", "fuse"],
        },
    )

    assert unknown_batch.status_code == 404
    assert unknown_batch.json()["detail"] == "batch_not_found"
    assert no_pairs.status_code == 422
    assert no_pairs.json()["detail"] == "no_pairs"
    assert bad_node.status_code == 422
    assert bad_node.json()["detail"] == "invalid_node"
    assert client.get("/api/v1/jobs").json() == []


def test_item_order_is_stable_across_reads(tmp_path: Path) -> None:
    client, _, input_dir = _client(tmp_path)
    (input_dir / "cam_2_20260101T000000_vi.png").write_bytes(b"vi")
    (input_dir / "cam_2_20260101T000000_ir.png").write_bytes(b"ir")
    job_id = _create(client, input_dir)["job_id"]

    first = client.get(f"/api/v1/jobs/{job_id}/items").json()
    second = client.get(f"/api/v1/jobs/{job_id}/items").json()

    assert [item["clip_id"] for item in first] == [
        "cam_1_20260101T000000",
        "cam_2_20260101T000000",
    ]
    assert first == second


def test_run_executes_check_pair_and_finishes_done(tmp_path: Path) -> None:
    client, _, input_dir = _client(tmp_path)
    job_id = _create(client, input_dir)["job_id"]

    response = client.post(f"/api/v1/jobs/{job_id}/run")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "done"
    assert payload["progress"]["percent"] == 100
    items = client.get(f"/api/v1/jobs/{job_id}/items").json()
    assert items[0]["status"] == "ok"
    assert items[0]["attempt"] == 1


def test_run_marks_missing_file_failed(tmp_path: Path) -> None:
    client, _, input_dir = _client(tmp_path)
    job_id = _create(client, input_dir, max_attempts=1)["job_id"]
    (input_dir / "cam_1_20260101T000000_ir.png").unlink()

    response = client.post(f"/api/v1/jobs/{job_id}/run")

    assert response.json()["status"] == "failed"
    item = client.get(f"/api/v1/jobs/{job_id}/items").json()[0]
    assert item["status"] == "failed"
    assert "ir_not_found" in item["error"]


def test_run_busy_job_is_409(tmp_path: Path) -> None:
    client, jobs, input_dir = _client(tmp_path)
    job_id = _create(client, input_dir)["job_id"]
    jobs.mark_running(job_id)

    response = client.post(f"/api/v1/jobs/{job_id}/run")

    assert response.status_code == 409
    assert response.json()["detail"] == "job_busy"


def test_unknown_job_endpoints_are_404(tmp_path: Path) -> None:
    client, _, _ = _client(tmp_path)

    for method, path in (
        ("get", "/api/v1/jobs/J-missing"),
        ("get", "/api/v1/jobs/J-missing/items"),
        ("post", "/api/v1/jobs/J-missing/run"),
    ):
        response = getattr(client, method)(path)
        assert response.status_code == 404
        assert response.json()["detail"] == "job_not_found"


def test_job_routes_are_absent_without_job_store(tmp_path: Path) -> None:
    batches = BatchStore(tmp_path / "state.db")
    client = TestClient(create_app({}, batches))

    assert client.get("/api/v1/jobs").status_code == 404
