from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nightlens.api import (
    EvidenceCatalog,
    UnknownBatch,
    create_app,
    parse_batch_roots,
    validate_host,
)
from nightlens.evidence import EvidenceNotFound
from nightlens.store import BatchStore, CandidateRecord


def _evidenced_root(tmp_path: Path, batch_id: str = "B1") -> Path:
    root = tmp_path / batch_id
    root.mkdir(parents=True, exist_ok=True)
    (root / "Eabc123.png").write_bytes(b"\x89PNG fake")
    return root


def _client(tmp_path: Path) -> TestClient:
    root = _evidenced_root(tmp_path)
    store = BatchStore(tmp_path / "state.db")
    return TestClient(create_app({root.name: root}, store))


def _seeded_client(tmp_path: Path) -> tuple[TestClient, BatchStore]:
    root = _evidenced_root(tmp_path)
    store = BatchStore(tmp_path / "state.db")
    store.create_batch(
        "B1",
        [
            CandidateRecord(id="c1", support=("ir",), n_independent=1),
            CandidateRecord(
                id="c2", support=("vi", "ir"), n_independent=2, vlm="confirm"
            ),
        ],
    )
    return TestClient(create_app({"B1": root}, store)), store


def test_catalog_resolves_known_batch_and_evidence(tmp_path: Path) -> None:
    root = _evidenced_root(tmp_path)
    catalog = EvidenceCatalog({root.name: root})

    assert catalog.resolve("B1", "Eabc123") == root / "Eabc123.png"


def test_catalog_rejects_unknown_batch(tmp_path: Path) -> None:
    root = _evidenced_root(tmp_path)
    catalog = EvidenceCatalog({root.name: root})

    with pytest.raises(UnknownBatch):
        catalog.resolve("B2", "Eabc123")


def test_catalog_keeps_traversal_guard(tmp_path: Path) -> None:
    root = _evidenced_root(tmp_path)
    (tmp_path / "secret.png").write_bytes(b"secret")
    catalog = EvidenceCatalog({root.name: root})

    with pytest.raises(EvidenceNotFound):
        catalog.resolve("B1", "../secret")
    with pytest.raises(EvidenceNotFound):
        catalog.resolve("B1", "Eabc123/../../secret")


def test_evidence_route_returns_png(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.get("/api/v1/batches/B1/evidence/Eabc123")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == b"\x89PNG fake"


def test_evidence_route_unknown_batch_or_id_is_404(tmp_path: Path) -> None:
    (tmp_path / "B1").mkdir()
    client = _client(tmp_path)

    unknown_batch = client.get("/api/v1/batches/B2/evidence/Eabc123")
    unknown_id = client.get("/api/v1/batches/B1/evidence/Emissing")

    assert unknown_batch.status_code == 404
    assert unknown_batch.json()["detail"] == "evidence_not_found"
    assert unknown_id.status_code == 404


def test_evidence_route_does_not_serve_traversal(tmp_path: Path) -> None:
    client = _client(tmp_path)
    (tmp_path / "B1" / "secret.png").write_bytes(b"secret")

    response = client.get("/api/v1/batches/B1/evidence/..%2Fsecret")

    assert response.status_code == 404
    assert b"secret" not in response.content


def test_grade_returns_counts_and_queue(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)

    response = client.post("/api/v1/batches/B1/grade")

    assert response.status_code == 200
    payload = response.json()
    assert payload["counts"] == {"high": 1, "mid": 0, "pending": 1, "normal": 0}
    assert [card["level"] for card in payload["queue"]] == ["high", "pending"]
    assert payload["report_version"] == 1
    report = client.get("/api/v1/batches/B1/report")
    assert report.status_code == 200
    assert report.json()["counts"] == payload["counts"]


def test_review_returns_version_and_keeps_old_report(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)
    client.post("/api/v1/batches/B1/grade")

    response = client.post(
        "/api/v1/alarms/AL-c1/review",
        json={"verdict": "reject", "reviewer": "ops"},
    )

    assert response.status_code == 200
    assert response.json() == {"report_version": 2, "level_after": "normal"}
    latest = client.get("/api/v1/batches/B1/report").json()
    first = client.get("/api/v1/batches/B1/report?version=1").json()
    assert latest["version"] == 2
    assert latest["counts"]["normal"] == 1
    assert first["version"] == 1
    assert first["counts"]["pending"] == 1


def test_invalid_verdict_is_422_and_does_not_write(tmp_path: Path) -> None:
    client, store = _seeded_client(tmp_path)
    client.post("/api/v1/batches/B1/grade")

    response = client.post("/api/v1/alarms/AL-c1/review", json={"verdict": "maybe"})

    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_verdict"
    assert store.reviews_for_alarm("AL-c1") == ()
    assert store.report("B1")["version"] == 1


def test_grade_and_review_unknown_ids_are_404(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)

    grade = client.post("/api/v1/batches/missing/grade")
    review = client.post("/api/v1/alarms/AL-missing/review", json={"verdict": "confirm"})

    assert grade.status_code == 404
    assert grade.json()["detail"] == "batch_not_found"
    assert review.status_code == 404
    assert review.json()["detail"] == "candidate_not_found"


def test_report_before_grade_is_404(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)

    response = client.get("/api/v1/batches/B1/report")

    assert response.status_code == 404
    assert response.json()["detail"] == "report_not_found"


def test_grade_invalid_candidate_is_422(tmp_path: Path) -> None:
    client, store = _seeded_client(tmp_path)
    store.create_batch(
        "B2",
        [
            CandidateRecord(
                id="bad",
                support=("vi",),
                derived_fused=True,
                n_independent=0,
            )
        ],
    )

    response = client.post("/api/v1/batches/B2/grade")

    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_candidate"


def test_http_host_must_be_loopback() -> None:
    assert validate_host("127.0.0.1") == "127.0.0.1"
    assert validate_host("::1") == "::1"
    with pytest.raises(ValueError):
        validate_host("0.0.0.0")


def test_batch_root_arguments_parse() -> None:
    roots = parse_batch_roots(["B1=/tmp/b1", "B2=relative/b2"])

    assert roots == {"B1": Path("/tmp/b1"), "B2": Path("relative/b2")}
    with pytest.raises(ValueError):
        parse_batch_roots(["broken"])
    with pytest.raises(ValueError):
        parse_batch_roots(["=missing"])


def test_cli_rejects_non_loopback_host_before_serving(capsys) -> None:
    from nightlens.api import main

    code = main(
        ["--state", "state.db", "--batch-root", "B1=/tmp/b1", "--host", "0.0.0.0"]
    )

    assert code == 2
    assert "loopback" in capsys.readouterr().err
