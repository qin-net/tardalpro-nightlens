from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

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


def _seeded_client(
    tmp_path: Path, *, auth_token: str | None = None
) -> tuple[TestClient, BatchStore]:
    root = _evidenced_root(tmp_path)
    store = BatchStore(tmp_path / "state.db")
    store.create_batch(
        "B1",
        [
            CandidateRecord(id="c1", support=("ir",), n_independent=1),
            CandidateRecord(
                id="c2",
                support=("vi", "ir"),
                n_independent=2,
                support_meta={
                    "vi": {"box": [1.0, 2.0, 20.0, 24.0], "score": 0.9, "cls": "person"},
                    "ir": {"box": [2.0, 3.0, 21.0, 25.0], "score": 0.8, "cls": "person"},
                },
            ),
        ],
    )
    return (
        TestClient(create_app({"B1": root}, store, auth_token=auth_token)),
        store,
    )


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


def _followup_client(tmp_path: Path) -> tuple[TestClient, BatchStore]:
    root = tmp_path / "B1"
    root.mkdir()
    (root / "Evi.png").write_bytes(b"\x89PNG vi")
    (root / "Eir.png").write_bytes(b"\x89PNG ir")
    store = BatchStore(tmp_path / "state.db")
    store.create_batch(
        "B1",
        [
            CandidateRecord(
                id="c1",
                support=("vi", "ir"),
                n_independent=2,
                evidence_ids=("Evi", "Eir"),
                evidence_meta={"vi": "Evi", "ir": "Eir"},
                support_meta={
                    "vi": {"box": [0.0, 0.0, 10.0, 10.0]},
                    "ir": {"box": [0.0, 0.0, 10.0, 10.0]},
                },
            )
        ],
    )
    store.grade("B1")
    return TestClient(create_app({"B1": root}, store)), store


def test_followup_answers_three_questions_with_refs(tmp_path: Path) -> None:
    client, _ = _followup_client(tmp_path)

    grade = client.post(
        "/api/v1/batches/B1/alarms/AL-c1/ask",
        json={"question": "grade_reason"},
    )
    location = client.post(
        "/api/v1/batches/B1/alarms/AL-c1/ask",
        json={"question": "evidence_location"},
    )
    priority = client.post(
        "/api/v1/batches/B1/alarms/AL-c1/ask",
        json={"question": "priority"},
    )

    assert grade.status_code == 200
    assert grade.json()["refused"] is False
    assert "R2" in grade.json()["answer"]
    assert {"type": "evidence", "id": "Evi"} in grade.json()["refs"]
    assert location.status_code == 200
    assert "/api/v1/batches/B1/evidence/Evi" in location.json()["answer"]
    assert priority.status_code == 200
    assert "预算 20 条" in priority.json()["answer"]


def test_followup_rejects_unknown_question_and_alarm(tmp_path: Path) -> None:
    client, _ = _followup_client(tmp_path)

    unknown_question = client.post(
        "/api/v1/batches/B1/alarms/AL-c1/ask",
        json={"question": "free_chat"},
    )
    unknown_alarm = client.post(
        "/api/v1/batches/B1/alarms/AL-missing/ask",
        json={"question": "grade_reason"},
    )

    assert unknown_question.status_code == 422
    assert unknown_alarm.status_code == 404


def test_followup_refuses_when_evidence_file_is_missing(tmp_path: Path) -> None:
    client, _ = _followup_client(tmp_path)
    (tmp_path / "B1" / "Eir.png").unlink()

    response = client.post(
        "/api/v1/batches/B1/alarms/AL-c1/ask",
        json={"question": "evidence_location"},
    )

    assert response.status_code == 200
    assert response.json()["refused"] is True
    assert "evidence:Eir" in response.json()["missing"]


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


def test_http_host_allows_loopback_without_token() -> None:
    assert validate_host("127.0.0.1") == "127.0.0.1"
    assert validate_host("::1") == "::1"
    assert validate_host("localhost") == "localhost"


def test_http_host_requires_token_for_lan_bind() -> None:
    assert validate_host("0.0.0.0", token="12345678") == "0.0.0.0"
    with pytest.raises(ValueError, match="token"):
        validate_host("0.0.0.0")
    with pytest.raises(ValueError, match="token"):
        validate_host("0.0.0.0", token="   ")


def test_http_host_rejects_other_interfaces_even_with_token() -> None:
    with pytest.raises(ValueError):
        validate_host("192.168.1.20", token="12345678")
    with pytest.raises(ValueError):
        validate_host("example.com", token="12345678")


def test_token_auth_guards_every_api_route(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path, auth_token="12345678")
    headers = {"Authorization": "Bearer 12345678"}

    for path in (
        "/api/v1",
        "/api/v1/",
        "/api/v1/batches",
        "/api/v1/batches/B1/report",
        "/api/v1/batches/B1/evidence/Eabc123",
        "/api/v1/batches/B1/alarms/AL-c1",
        "/api/v1/alarms/AL-c1/reviews",
    ):
        assert client.get(path).status_code == 401, path
        assert (
            client.get(path, headers={"Authorization": "Bearer wrong"}).status_code
            == 401
        ), path

    assert client.get("/api/v1/batches", headers=headers).status_code == 200
    assert (
        client.get("/api/v1/batches/B1/evidence/Eabc123", headers=headers).status_code
        == 200
    )


def test_token_client_can_review_but_not_grade(tmp_path: Path) -> None:
    client, store = _seeded_client(tmp_path, auth_token="12345678")
    headers = {"Authorization": "Bearer 12345678"}

    assert client.post("/api/v1/batches/B1/grade").status_code == 401
    forbidden = client.post("/api/v1/batches/B1/grade", headers=headers)
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"] == "forbidden"

    store.grade("B1")
    review = client.post(
        "/api/v1/alarms/AL-c1/review",
        headers=headers,
        json={"verdict": "reject"},
    )
    assert review.status_code == 200
    assert review.json()["report_version"] == 2


def test_token_auth_keeps_static_shell_public(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path, auth_token="12345678")

    shell = client.get("/")
    script = client.get("/static/app.js")

    assert shell.status_code == 200
    assert script.status_code == 200
    assert client.get("/api/v1/batches").status_code == 401


def test_batch_root_arguments_parse() -> None:
    roots = parse_batch_roots(["B1=/tmp/b1", "B2=relative/b2"])

    assert roots == {"B1": Path("/tmp/b1"), "B2": Path("relative/b2")}
    with pytest.raises(ValueError):
        parse_batch_roots(["broken"])
    with pytest.raises(ValueError):
        parse_batch_roots(["=missing"])


def test_cli_rejects_lan_bind_without_token(capsys) -> None:
    from nightlens.api import main

    code = main(
        ["--state", "state.db", "--batch-root", "B1=/tmp/b1", "--host", "0.0.0.0"]
    )

    assert code == 2
    assert "token" in capsys.readouterr().err


def test_list_batches_route_reports_versions_and_counts(tmp_path: Path) -> None:
    client, store = _seeded_client(tmp_path)
    store.create_batch("B2", [])

    ungraded = client.get("/api/v1/batches")

    assert ungraded.status_code == 200
    batches = ungraded.json()["batches"]
    assert [batch["batch_id"] for batch in batches] == ["B2", "B1"]
    assert batches[0]["graded"] is False
    assert batches[0]["latest_version"] is None
    assert batches[0]["counts"] == {"high": 0, "mid": 0, "pending": 0, "normal": 0}

    client.post("/api/v1/batches/B1/grade")
    graded = client.get("/api/v1/batches").json()["batches"][1]
    assert graded["graded"] is True
    assert graded["latest_version"] == 1
    assert graded["counts"] == {"high": 1, "mid": 0, "pending": 1, "normal": 0}


def test_alarm_detail_route_returns_alarm_and_candidates(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)
    client.post("/api/v1/batches/B1/grade")

    response = client.get("/api/v1/batches/B1/alarms/AL-c2")

    assert response.status_code == 200
    payload = response.json()
    assert payload["alarm"]["id"] == "AL-c2"
    assert payload["alarm"]["level"] == "high"
    assert payload["alarm"]["candidate_ids"] == ["c2"]
    assert payload["alarm"]["reason_codes"] == ["double_source_matched"]
    assert payload["candidates"][0]["candidate_id"] == "c2"
    assert payload["candidates"][0]["evidence"] == {
        "vi": None,
        "ir": None,
        "crop": None,
    }


def test_alarm_detail_route_unknown_ids_are_404(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)
    client.post("/api/v1/batches/B1/grade")

    missing_batch = client.get("/api/v1/batches/missing/alarms/AL-c1")
    missing_alarm = client.get("/api/v1/batches/B1/alarms/AL-missing")

    assert missing_batch.status_code == 404
    assert missing_batch.json()["detail"] == "batch_not_found"
    assert missing_alarm.status_code == 404
    assert missing_alarm.json()["detail"] == "alarm_not_found"


def test_alarm_by_id_route_skips_batch_lookup(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)
    client.post("/api/v1/batches/B1/grade")

    response = client.get("/api/v1/alarms/AL-c2")

    assert response.status_code == 200
    assert response.json()["alarm"]["batch_id"] == "B1"
    assert client.get("/api/v1/alarms/AL-missing").status_code == 404


def test_report_versions_budget_and_markdown_export(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)
    client.post("/api/v1/batches/B1/grade")
    client.post("/api/v1/alarms/AL-c1/review", json={"verdict": "reject"})

    report = client.get("/api/v1/batches/B1/report").json()

    assert report["versions"] == [1, 2]
    assert report["review_budget"] == 20
    assert report["over_budget"] is False
    assert report["suggestion"] is None

    markdown = client.get("/api/v1/batches/B1/report.md")

    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert "夜瞳" in markdown.text
    assert "v2" in markdown.text
    assert "v1" in client.get("/api/v1/batches/B1/report.md?version=1").text


def test_ungraded_batch_has_no_markdown(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)

    response = client.get("/api/v1/batches/B1/report.md")

    assert response.status_code == 404
    assert response.json()["detail"] == "report_not_found"


def test_review_history_routes_include_report_version(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)
    client.post("/api/v1/batches/B1/grade")
    client.post("/api/v1/alarms/AL-c1/review", json={"verdict": "reject"})

    by_alarm = client.get("/api/v1/alarms/AL-c1/reviews")
    by_batch = client.get("/api/v1/batches/B1/reviews")

    assert by_alarm.status_code == 200
    assert by_batch.status_code == 200
    expected = [
        {
            "id": "1",
            "alarm_id": "AL-c1",
            "verdict": "reject",
            "note": "",
            "reviewer": "",
            "created_at": by_alarm.json()["reviews"][0]["created_at"],
            "report_version": 2,
        }
    ]
    assert by_alarm.json()["reviews"] == expected
    assert by_batch.json()["reviews"] == expected


def test_review_history_routes_unknown_ids_are_404(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)

    missing_alarm = client.get("/api/v1/alarms/AL-missing/reviews")
    missing_batch = client.get("/api/v1/batches/missing/reviews")

    assert missing_alarm.status_code == 404
    assert missing_alarm.json()["detail"] == "alarm_not_found"
    assert missing_batch.status_code == 404
    assert missing_batch.json()["detail"] == "batch_not_found"


def test_static_shell_serves_history_routes(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)

    for path in ("/", "/batch/B1", "/batch/B1/reviews", "/alarm/AL-c1", "/job/J-1"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["content-type"].startswith("text/html")
        assert "NightLens" in response.text

    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "javascript" in script.headers["content-type"]


def test_static_mount_does_not_swallow_api_routes(tmp_path: Path) -> None:
    client, _ = _seeded_client(tmp_path)

    response = client.get("/api/v1/batches/B1/report")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["detail"] == "report_not_found"


def test_web_assets_are_offline_only() -> None:
    web = Path(__file__).resolve().parent.parent / "web"
    assets = [
        path for path in web.rglob("*") if path.suffix in {".html", ".js", ".css"}
    ]

    assert assets, "web/ 静态壳必须存在"
    for path in assets:
        text = path.read_text(encoding="utf-8")
        assert "http://" not in text, path
        assert "https://" not in text, path
        assert "//cdn" not in text, path


def test_web_assets_never_inject_server_strings_as_html() -> None:
    web = Path(__file__).resolve().parent.parent / "web"

    for name in ("app.js", "logic.js"):
        text = (web / name).read_text(encoding="utf-8")
        assert "innerHTML" not in text, name
        assert "document.write" not in text, name
        assert "eval(" not in text, name


def test_synthetic_flow_from_list_to_review_record(tmp_path: Path) -> None:
    root = tmp_path / "B1"
    root.mkdir()
    Image.new("RGB", (32, 32), (24, 24, 24)).save(root / "Evi.png")
    Image.new("RGB", (32, 32), (40, 40, 40)).save(root / "Eir.png")
    store = BatchStore(tmp_path / "state.db")
    store.create_batch(
        "B1",
        [
            CandidateRecord(
                id="c1",
                support=("vi", "ir"),
                n_independent=2,
                evidence_ids=("Evi", "Eir"),
                evidence_meta={"vi": "Evi", "ir": "Eir"},
                support_meta={
                    "vi": {"box": [1.0, 2.0, 20.0, 24.0], "score": 0.9, "cls": "person"},
                    "ir": {"box": [2.0, 3.0, 21.0, 25.0], "score": 0.8, "cls": "person"},
                },
            )
        ],
    )
    client = TestClient(create_app({"B1": root}, store))

    assert client.get("/").status_code == 200
    assert client.post("/api/v1/batches/B1/grade").status_code == 200
    detail = client.get("/api/v1/alarms/AL-c1").json()
    assert detail["candidates"][0]["support"]["vi"]["box"] == [1.0, 2.0, 20.0, 24.0]
    image = client.get("/api/v1/batches/B1/evidence/Evi")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"

    for page in ("/batch/B1", "/batch/B1/reviews", "/alarm/AL-c1", "/job/J-1"):
        response = client.get(page)
        assert response.status_code == 200
        assert "NightLens" in response.text

    outcome = client.post(
        "/api/v1/alarms/AL-c1/review",
        json={"verdict": "reject", "note": "<img src=x onerror=alert(1)>"},
    ).json()
    assert outcome == {"report_version": 2, "level_after": "mid"}
    reviews = client.get("/api/v1/batches/B1/reviews").json()["reviews"]
    assert reviews[0]["report_version"] == 2
    assert reviews[0]["note"] == "<img src=x onerror=alert(1)>"
    assert client.get("/api/v1/batches/B1/report").json()["versions"] == [1, 2]
