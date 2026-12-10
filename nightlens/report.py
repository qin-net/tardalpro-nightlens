"""模板简报：report.json + report.md，渲染失败时降级为仅 JSON。"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

LEVELS = ("high", "mid", "pending", "normal")


@dataclass(frozen=True)
class AlarmCard:
    id: str
    level: str
    candidate_ids: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    reason_codes: tuple[str, ...] = ()
    rank: int = 0


@dataclass(frozen=True)
class Anomaly:
    clip_id: str | None
    reasons: tuple[str, ...]
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReportData:
    batch_id: str
    version: int = 1
    alarms: tuple[AlarmCard, ...] = ()
    anomalies: tuple[Anomaly, ...] = ()
    manifest_ref: str | None = None
    normal_count: int = 0
    negative_evidence: int = 0
    counts_override: dict[str, int] | None = None
    review_budget: int = 20
    deferred_count: int = 0
    over_budget: bool = False
    suggestion: str | None = None


@dataclass(frozen=True)
class ReportBundle:
    json_text: str
    markdown_text: str | None
    status: str
    counts: dict[str, int]


def _counts(data: ReportData) -> dict[str, int]:
    counts = {level: 0 for level in LEVELS}
    counts["normal"] = data.normal_count
    for alarm in data.alarms:
        counts[alarm.level] = counts.get(alarm.level, 0) + 1
    if data.counts_override is not None:
        counts.update(data.counts_override)
    return counts


def _payload(data: ReportData) -> dict:
    return {
        "batch_id": data.batch_id,
        "version": data.version,
        "status": "done",
        "counts": _counts(data),
        "queue": [asdict(alarm) for alarm in data.alarms],
        "anomalies": [asdict(anomaly) for anomaly in data.anomalies],
        "manifest_ref": data.manifest_ref,
        "negative_evidence": data.negative_evidence,
        "review_budget": data.review_budget,
        "deferred_count": data.deferred_count,
        "over_budget": data.over_budget,
        "suggestion": data.suggestion,
    }


def render_markdown(payload: dict) -> str:
    """固定句式模板；不调用大模型，保证可复现。"""
    counts = payload["counts"]
    lines = [
        "# 夜瞳夜间复核简报",
        "",
        f"- 批次：{payload['batch_id']}",
        f"- 版本：v{payload['version']}",
        f"- 告警：{len(payload['queue'])} 条",
        f"- 正常：{counts['normal']} 条",
        f"- 阴性证据：{payload['negative_evidence']} 条",
        f"- 复核队列：{len(payload['queue'])} 条（预算 {payload['review_budget']}）",
        f"- 推迟：{payload['deferred_count']} 条",
        "",
        "## 分级计数",
        "",
        "| 等级 | 数量 |",
        "|---|---|",
    ]
    for level in LEVELS:
        lines.append(f"| {level} | {counts[level]} |")

    if not payload["queue"]:
        lines.extend(["", "本批无可疑目标。"])
    else:
        lines.extend(["", "## 告警"])
        for alarm in payload["queue"]:
            lines.extend(
                [
                    "",
                    f"### {alarm['id']} · {alarm['level']}",
                    f"- 候选：{', '.join(alarm['candidate_ids'])}",
                    f"- 理由：{', '.join(alarm['reason_codes'])}",
                    f"- 证据：{', '.join(alarm['evidence_ids'])}",
                ]
            )

    if payload["anomalies"]:
        lines.extend(["", "## 输入异常"])
        for anomaly in payload["anomalies"]:
            clip = anomaly["clip_id"] or "（未知）"
            lines.append(f"- {clip}：{', '.join(anomaly['reasons'])}")

    if payload["manifest_ref"]:
        lines.extend(["", f"manifest：{payload['manifest_ref']}"])

    return "\n".join(lines) + "\n"


def render_report(
    data: ReportData,
    renderer: Callable[[dict], str] = render_markdown,
) -> ReportBundle:
    """渲染简报；模板异常时仍产出 JSON，状态标记 degraded。"""
    payload = _payload(data)
    try:
        markdown_text = renderer(payload)
        if not isinstance(markdown_text, str):
            raise TypeError("renderer must return str")
    except Exception:  # noqa: BLE001 — 降级契约：任何模板异常都只出 JSON
        payload["status"] = "degraded"
        markdown_text = None
    else:
        payload["status"] = "done"

    return ReportBundle(
        json_text=json.dumps(payload, ensure_ascii=False, indent=2),
        markdown_text=markdown_text,
        status=payload["status"],
        counts=payload["counts"],
    )


def write_report(
    bundle: ReportBundle, out_dir: Path, *, version: int = 1
) -> tuple[Path, Path | None]:
    """写出简报；v1 用 report.*，复核后的版本用 report_v{n}.* 并保留旧文件。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = "report" if version == 1 else f"report_v{version}"
    json_path = out_dir / f"{prefix}.json"
    json_path.write_text(bundle.json_text, encoding="utf-8")
    if bundle.markdown_text is None:
        return json_path, None

    md_path = out_dir / f"{prefix}.md"
    md_path.write_text(bundle.markdown_text, encoding="utf-8")
    return json_path, md_path
