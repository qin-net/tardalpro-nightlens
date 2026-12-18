import itertools
from pathlib import Path

from nightlens.agent_tools import TOOL_NAMES, AgentToolbox
from nightlens.store import BatchStore, CandidateRecord

_COUNTER = itertools.count()


def _store(tmp_path: Path) -> BatchStore:
    store = BatchStore(tmp_path / f"state-{next(_COUNTER)}.db")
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
            ),
            CandidateRecord(
                id="c2",
                support=("vi", "ir"),
                n_independent=2,
                evidence_ids=("Evi2", "Eir2"),
                evidence_meta={"vi": "Evi2", "ir": "Eir2"},
                support_meta={
                    "vi": {"box": [0.0, 0.0, 10.0, 10.0]},
                    "ir": {"box": [0.0, 0.0, 10.0, 10.0]},
                },
            ),
            CandidateRecord(
                id="c3",
                support=("vi",),
                n_independent=1,
                derived_fused=True,
                evidence_ids=("Evi3",),
                evidence_meta={"vi": "Evi3"},
                support_meta={"vi": {"box": [0.0, 0.0, 10.0, 10.0]}},
            ),
        ],
    )
    store.grade("B1")
    return store


def test_tool_names_are_fixed_readonly_set(tmp_path: Path) -> None:
    toolbox = AgentToolbox(_store(tmp_path), "B1")

    assert toolbox.names() == TOOL_NAMES
    assert set(TOOL_NAMES) == {
        "get_alarm",
        "get_evidence",
        "get_report_summary",
        "list_queue",
        "find_similar",
        "list_reviews",
    }
    for name in TOOL_NAMES:
        assert not any(word in name for word in ("set", "update", "delete", "grade", "write", "create", "remove"))


def test_get_alarm_returns_boxes_rules_and_evidence(tmp_path: Path) -> None:
    toolbox = AgentToolbox(_store(tmp_path), "B1")

    result = toolbox.call("get_alarm", {"alarm_id": "AL-c1"})

    assert result["ok"] is True
    data = result["data"]
    assert data["alarm"]["level"] == "high"
    assert data["alarm"]["reason_codes"] == ["double_source_matched"]
    assert data["alarm"]["evidence_ids"] == ["Evi", "Eir"]
    assert data["support"]["vi"]["box"] == [0.0, 0.0, 10.0, 10.0]


def test_get_alarm_missing_alarm_is_structured_error(tmp_path: Path) -> None:
    toolbox = AgentToolbox(_store(tmp_path), "B1")

    result = toolbox.call("get_alarm", {"alarm_id": "AL-nope"})

    assert result == {"ok": False, "data": None, "error": "alarm_not_found"}


def test_get_evidence_reports_kind_and_existence(tmp_path: Path) -> None:
    toolbox = AgentToolbox(
        _store(tmp_path), "B1", evidence_exists=lambda eid: eid == "Evi"
    )

    found = toolbox.call("get_evidence", {"evidence_id": "Evi"})
    missing = toolbox.call("get_evidence", {"evidence_id": "Evi2"})

    assert found["ok"] is True
    assert found["data"]["kind"] == "vi"
    assert found["data"]["exists"] is True
    assert found["data"]["url"] == "/api/v1/batches/B1/evidence/Evi"
    assert missing["ok"] is True
    assert missing["data"]["exists"] is False


def test_list_queue_enforces_limit_bound(tmp_path: Path) -> None:
    toolbox = AgentToolbox(_store(tmp_path), "B1")

    ok = toolbox.call("list_queue", {"limit": 2})
    too_many = toolbox.call("list_queue", {"limit": 21})
    zero = toolbox.call("list_queue", {"limit": 0})
    bad = toolbox.call("list_queue", {"limit": "x"})

    assert ok["ok"] is True
    assert [item["id"] for item in ok["data"]["items"]] == ["AL-c1", "AL-c2"]
    assert too_many == {"ok": False, "data": None, "error": "invalid_limit"}
    assert zero["error"] == "invalid_limit"
    assert bad["error"] == "invalid_limit"


def test_find_similar_prefers_same_reason_code_and_excludes_self(tmp_path: Path) -> None:
    toolbox = AgentToolbox(_store(tmp_path), "B1")

    result = toolbox.call("find_similar", {"alarm_id": "AL-c1", "limit": 3})

    assert result["ok"] is True
    ids = [item["id"] for item in result["data"]["items"]]
    assert "AL-c1" not in ids
    assert ids[0] == "AL-c2"
    assert result["data"]["items"][0]["matched_on"] == "reason_code"
    assert result["data"]["items"][0]["shared_codes"] == ["double_source_matched"]
    assert toolbox.call("find_similar", {"alarm_id": "AL-c1", "limit": 4})["error"] == "invalid_limit"


def test_list_reviews_empty_then_records_and_cross_batch_guard(tmp_path: Path) -> None:
    store = _store(tmp_path)
    toolbox = AgentToolbox(store, "B1")

    empty = toolbox.call("list_reviews", {"alarm_id": "AL-c1"})
    store.review("AL-c1", "confirm", note="核对过", reviewer="张")
    after = toolbox.call("list_reviews", {"alarm_id": "AL-c1"})
    other = AgentToolbox(store, "B2")

    assert empty["ok"] is True and empty["data"]["items"] == []
    assert after["ok"] is True
    item = after["data"]["items"][0]
    assert item["verdict"] == "confirm"
    assert item["reviewer"] == "张"
    assert item["report_version"] == 2
    assert other.call("list_reviews", {"alarm_id": "AL-c1"})["error"] == "not_found"


def test_unknown_tool_is_structured_error(tmp_path: Path) -> None:
    toolbox = AgentToolbox(_store(tmp_path), "B1")

    assert toolbox.call("set_grade", {}) == {
        "ok": False,
        "data": None,
        "error": "unknown_tool",
    }
