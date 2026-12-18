from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from nightlens.api import create_app
from nightlens.store import BatchStore, CandidateRecord


def _setup(tmp_path: Path, planner: Any, **kwargs: Any) -> tuple[TestClient, BatchStore]:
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
    return TestClient(create_app({"B1": root}, store, planner=planner, **kwargs)), store


class ScriptedPlanner:
    def __init__(self, decisions: list[Any]) -> None:
        self._decisions = list(decisions)

    def plan(self, question: str, context: Any) -> Any:
        if not self._decisions:
            return {"action": "answer", "template": "A1", "refs": []}
        decision = self._decisions.pop(0)
        if isinstance(decision, Exception):
            raise decision
        return decision


AGENT_URL = "/api/v1/batches/B1/alarms/AL-c1/agent"


def test_agent_endpoint_runs_tools_renders_and_records_trace(tmp_path: Path) -> None:
    planner = ScriptedPlanner(
        [
            {"action": "tool", "tool": "get_alarm", "args": {"alarm_id": "AL-c1"}},
            {"action": "answer", "template": "A1", "refs": ["R2", "Evi"]},
        ]
    )
    client, _ = _setup(tmp_path, planner)

    response = client.post(AGENT_URL, json={"question": "这条为什么是高？"})

    assert response.status_code == 200
    body = response.json()
    assert body["refused"] is False
    assert body["degraded"] is False
    assert body["fallback"] is None
    assert "R2" in body["answer"]
    assert {"type": "rule", "id": "R2"} in body["refs"]
    assert {"type": "evidence", "id": "Evi"} in body["refs"]
    assert body["steps"] == [
        {"tool": "get_alarm", "args": {"alarm_id": "AL-c1"}, "ok": True, "error": None}
    ]
    assert body["trace_id"]

    traces = client.get(f"{AGENT_URL}/traces")
    assert traces.status_code == 200
    items = traces.json()["traces"]
    assert len(items) == 1
    assert items[0]["trace_id"] == body["trace_id"]
    assert items[0]["question"] == "这条为什么是高？"
    assert items[0]["steps"] == body["steps"]
    assert items[0]["degraded"] is False


def test_agent_degrades_to_fixed_answer_identical_to_ask(tmp_path: Path) -> None:
    client, _ = _setup(tmp_path, ScriptedPlanner([RuntimeError("ollama down")]))

    agent = client.post(AGENT_URL, json={"question": "这条为什么是高？"})
    fixed = client.post(
        "/api/v1/batches/B1/alarms/AL-c1/ask",
        json={"question": "grade_reason"},
    )

    assert agent.status_code == 200
    body = agent.json()
    assert body["degraded"] is True
    assert body["fallback"] == "fixed"
    assert body["answer"] == fixed.json()["answer"]
    assert body["refs"] == fixed.json()["refs"]


def test_agent_without_planner_or_mapping_refuses_unavailable(tmp_path: Path) -> None:
    client, _ = _setup(tmp_path, None)

    response = client.post(AGENT_URL, json={"question": "今天天气如何？"})

    body = response.json()
    assert response.status_code == 200
    assert body["refused"] is True
    assert body["degraded"] is True
    assert body["fallback"] is None
    assert body["missing"] == ["agent_unavailable"]


def test_agent_refusal_records_trace(tmp_path: Path) -> None:
    planner = ScriptedPlanner([{"action": "refuse", "reason": "out_of_scope"}])
    client, _ = _setup(tmp_path, planner)

    response = client.post(AGENT_URL, json={"question": "帮我订机票"})

    body = response.json()
    assert body["refused"] is True
    assert body["degraded"] is False
    assert body["missing"] == ["supported_questions"]
    trace = client.get(f"{AGENT_URL}/traces").json()["traces"][0]
    assert trace["refused"] is True


def test_agent_validation_and_not_found(tmp_path: Path) -> None:
    client, _ = _setup(tmp_path, ScriptedPlanner([]))

    empty = client.post(AGENT_URL, json={"question": "   "})
    blank = client.post(AGENT_URL, json={"question": ""})
    too_long = client.post(AGENT_URL, json={"question": "问" * 201})
    missing_alarm = client.post(
        "/api/v1/batches/B1/alarms/AL-missing/agent", json={"question": "为什么？"}
    )
    missing_batch = client.post(
        "/api/v1/batches/NOPE/alarms/AL-c1/agent", json={"question": "为什么？"}
    )
    traces_missing = client.get(
        "/api/v1/batches/B1/alarms/AL-missing/agent/traces"
    )
    bad_limit = client.get(f"{AGENT_URL}/traces?limit=101")

    assert empty.status_code == 422
    assert blank.status_code == 422
    assert too_long.status_code == 422
    assert missing_alarm.status_code == 404
    assert missing_alarm.json()["detail"] == "alarm_not_found"
    assert missing_batch.status_code == 404
    assert missing_batch.json()["detail"] == "batch_not_found"
    assert traces_missing.status_code == 404
    assert bad_limit.status_code == 422


def test_agent_endpoints_require_token_on_lan(tmp_path: Path) -> None:
    planner = ScriptedPlanner([])
    client, _ = _setup(tmp_path, planner, auth_token="12345678")
    headers = {"Authorization": "Bearer 12345678"}

    unauthenticated = client.post(AGENT_URL, json={"question": "为什么？"})
    unauthenticated_traces = client.get(f"{AGENT_URL}/traces")
    ok = client.post(AGENT_URL, json={"question": "为什么？"}, headers=headers)
    traces = client.get(f"{AGENT_URL}/traces", headers=headers)
    grade = client.post("/api/v1/batches/B1/grade", headers=headers)

    assert unauthenticated.status_code == 401
    assert unauthenticated_traces.status_code == 401
    assert ok.status_code == 200
    assert traces.status_code == 200
    assert grade.status_code == 403
