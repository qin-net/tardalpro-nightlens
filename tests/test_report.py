import json
from pathlib import Path

from nightlens.report import (
    AlarmCard,
    Anomaly,
    ReportData,
    render_report,
    write_report,
)


def _alarm(
    alarm_id: str,
    level: str,
    *,
    evidence: tuple[str, ...] = ("E1",),
    reasons: tuple[str, ...] = ("double_source_confirmed",),
) -> AlarmCard:
    return AlarmCard(
        id=alarm_id,
        level=level,
        candidate_ids=(f"{alarm_id}-c",),
        evidence_ids=evidence,
        reason_codes=reasons,
        rank=1,
    )


def _data(**overrides: object) -> ReportData:
    base = {
        "batch_id": "B1",
        "version": 1,
        "alarms": (_alarm("A1", "high"), _alarm("A2", "mid")),
        "anomalies": (),
        "manifest_ref": "M1",
        "normal_count": 3,
        "negative_evidence": 2,
    }
    base.update(overrides)
    return ReportData(**base)  # type: ignore[arg-type]


def test_counts_by_level_include_normal() -> None:
    bundle = render_report(_data())
    payload = json.loads(bundle.json_text)

    assert payload["counts"] == {"high": 1, "mid": 1, "pending": 0, "normal": 3}
    assert bundle.counts == payload["counts"]


def test_markdown_contains_batch_alarm_and_reason() -> None:
    bundle = render_report(_data())

    assert bundle.status == "done"
    assert bundle.markdown_text is not None
    text = bundle.markdown_text
    assert "B1" in text
    assert "A1" in text
    assert "double_source_confirmed" in text
    assert "E1" in text


def test_empty_alarms_says_no_suspicious_targets() -> None:
    bundle = render_report(_data(alarms=(), normal_count=5, negative_evidence=4))

    assert bundle.markdown_text is not None
    assert "本批无可疑目标" in bundle.markdown_text
    assert "5" in bundle.markdown_text


def test_anomalies_are_rendered() -> None:
    anomaly = Anomaly(clip_id="clipX", reasons=("missing_vi",), paths=("clipX_ir.png",))
    bundle = render_report(_data(anomalies=(anomaly,)))
    payload = json.loads(bundle.json_text)

    assert payload["anomalies"][0]["reasons"] == ["missing_vi"]
    assert bundle.markdown_text is not None
    assert "clipX" in bundle.markdown_text
    assert "missing_vi" in bundle.markdown_text


def test_render_failure_degrades_to_json_only() -> None:
    def broken(payload: dict) -> str:
        raise RuntimeError("template broken")

    bundle = render_report(_data(), renderer=broken)
    payload = json.loads(bundle.json_text)

    assert bundle.status == "degraded"
    assert bundle.markdown_text is None
    assert payload["status"] == "degraded"
    assert payload["counts"]["high"] == 1


def test_manifest_ref_is_preserved() -> None:
    bundle = render_report(_data(manifest_ref="manifest-run-7"))
    payload = json.loads(bundle.json_text)

    assert payload["manifest_ref"] == "manifest-run-7"


def test_write_report_writes_both_files(tmp_path: Path) -> None:
    bundle = render_report(_data())

    json_path, md_path = write_report(bundle, tmp_path)

    assert json_path.exists() and md_path is not None and md_path.exists()
    assert json.loads(json_path.read_text(encoding="utf-8"))["batch_id"] == "B1"


def test_write_report_degraded_writes_only_json(tmp_path: Path) -> None:
    def broken(payload: dict) -> str:
        raise RuntimeError("template broken")

    bundle = render_report(_data(), renderer=broken)

    json_path, md_path = write_report(bundle, tmp_path)

    assert json_path.exists()
    assert md_path is None
    assert not (tmp_path / "report.md").exists()


def test_counts_override_includes_deferred_candidates() -> None:
    data = ReportData(
        batch_id="B1",
        alarms=(_alarm("A1", "mid"),),
        counts_override={"high": 0, "mid": 2, "pending": 0, "normal": 0},
    )

    payload = json.loads(render_report(data).json_text)

    assert payload["counts"]["mid"] == 2


def test_deferred_count_is_reported_in_json_and_markdown() -> None:
    data = _data(deferred_count=30)

    bundle = render_report(data)
    payload = json.loads(bundle.json_text)

    assert payload["deferred_count"] == 30
    assert bundle.markdown_text is not None
    assert "推迟：30 条" in bundle.markdown_text
