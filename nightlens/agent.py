"""spec 009：有边界的研判 agent。

模型只决定「调哪个只读工具」或「用哪个模板 + 引用哪些 id」；事实句由确定性
渲染器从工具结果生成。模型不可用、超时、输出非法或引用不存在的 id 时，回退到
008 的三类固定问答；问题不在五类模板内则拒答。不写库、不改等级。
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from nightlens import followup
from nightlens.agent_tools import AgentToolbox
from nightlens.followup import Answer, AnswerRef
from nightlens.grade import iou

TEMPLATES = ("A1", "A2", "A3", "A4", "A5")
MAX_STEPS = 4
STEP_TIMEOUT = 5.0
TOTAL_BUDGET = 10.0
AGENT_MODEL_ENV = "NIGHTLENS_AGENT_MODEL"
DEFAULT_AGENT_MODEL = "qwen2.5:3b"
AGENT_OLLAMA_URL = "http://127.0.0.1:11434/api/generate"

OUT_OF_SCOPE_TEXT = (
    "当前只支持定级依据、证据位置、处置优先级、相似对比、复核历史五类问题。"
)
UNAVAILABLE_TEXT = "当前无法使用研判助手。"
INSUFFICIENT_TEXT = "证据不足，无法回答该问题。"

VERDICT_LABELS = {"confirm": "确认", "reject": "驳回", "note": "仅备注"}
LEVEL_LABELS = {"high": "高", "mid": "中", "pending": "待确认", "normal": "正常"}


class PlannerError(RuntimeError):
    """模型不可用或输出不是合法决策。"""


class Planner(Protocol):
    def plan(
        self, question: str, context: Sequence[Mapping[str, Any]]
    ) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class AgentStep:
    tool: str
    args: dict[str, Any]
    ok: bool
    error: str | None = None


@dataclass(frozen=True)
class AgentOutcome:
    answer: str
    refs: tuple[AnswerRef, ...] = ()
    refused: bool = False
    missing: tuple[str, ...] = ()
    degraded: bool = False
    fallback: str | None = None
    steps: tuple[AgentStep, ...] = ()
    trace_id: str = ""


@dataclass
class _Run:
    toolbox: AgentToolbox
    batch_id: str
    alarm_id: str
    steps: list[AgentStep] = field(default_factory=list)
    results: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


def _collect_ids(value: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(value, str):
        out.add(value)
    elif isinstance(value, Mapping):
        for item in value.values():
            out |= _collect_ids(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            out |= _collect_ids(item)
    return out


def map_fixed_kind(question: str) -> str | None:
    """降级时把自由问题映射回 008 的三类固定问题；映射不了返回 None。"""
    text = question or ""
    if any(key in text for key in ("为什么", "等级", "定级", "依据", "原因", "规则")):
        return "grade_reason"
    if any(key in text for key in ("证据", "框", "位置", "在哪", "图")):
        return "evidence_location"
    if any(key in text for key in ("先看", "优先", "排序", "预算", "推迟", "今晚", "哪几条")):
        return "priority"
    return None


def _level(value: Any) -> str:
    key = str(value or "")
    return LEVEL_LABELS.get(key, key or "未知")


def _rules(codes: Sequence[str]) -> str:
    labels = []
    for code in codes:
        info = followup.REASONS.get(code)
        if info:
            labels.append(f"{info[0]}")
        else:
            labels.append(str(code))
    return "+".join(dict.fromkeys(labels)) or "无规则码"


def _fetch(
    run: _Run, tool: str, args: dict[str, Any]
) -> dict[str, Any] | None:
    response = run.toolbox.call(tool, args)
    ok = bool(response.get("ok"))
    run.steps.append(
        AgentStep(tool, dict(args), ok, None if ok else response.get("error"))
    )
    if not ok:
        return None
    data = response.get("data")
    if isinstance(data, dict):
        run.results.setdefault(tool, []).append(data)
        return data
    return None


def _cached(
    run: _Run,
    tool: str,
    args: dict[str, Any],
    predicate: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any] | None:
    for data in run.results.get(tool, []):
        if predicate is None or predicate(data):
            return data
    return _fetch(run, tool, args)


def _alarm_pred(alarm_id: str) -> Callable[[dict[str, Any]], bool]:
    def check(data: dict[str, Any]) -> bool:
        return (data.get("alarm") or {}).get("id") == alarm_id

    return check


def _evidence_pred(evidence_id: str) -> Callable[[dict[str, Any]], bool]:
    def check(item: dict[str, Any]) -> bool:
        return item.get("evidence_id") == evidence_id

    return check


def _boxes(support: Mapping[str, Any]) -> dict[str, tuple[float, float, float, float]]:
    boxes: dict[str, tuple[float, float, float, float]] = {}
    for source in ("vi", "ir"):
        hit = support.get(source) if isinstance(support, Mapping) else None
        box = hit.get("box") if isinstance(hit, Mapping) else None
        if isinstance(box, (list, tuple)) and len(box) == 4:
            try:
                boxes[source] = tuple(float(v) for v in box)  # type: ignore[assignment]
            except (TypeError, ValueError):
                continue
    return boxes


def _refused(message: str, missing: Sequence[str]) -> AgentOutcome:
    return AgentOutcome(message, refused=True, missing=tuple(missing))


def _render_a1(run: _Run) -> AgentOutcome:
    data = _cached(run, "get_alarm", {"alarm_id": run.alarm_id}, _alarm_pred(run.alarm_id))
    if data is None:
        return _refused("证据不足，无法解释定级。", ("alarm",))
    alarm = {**(data.get("alarm") or {}), "batch_id": run.batch_id}
    candidate = {"support": data.get("support") or {}, "derived": data.get("derived") or {}}
    answer = followup.answer("grade_reason", alarm, {}, candidate, None)
    return _from_answer(answer)


def _render_a2(run: _Run) -> AgentOutcome:
    data = _cached(run, "get_alarm", {"alarm_id": run.alarm_id}, _alarm_pred(run.alarm_id))
    if data is None:
        return _refused("证据不足，无法给出位置。", ("alarm",))
    alarm = {**(data.get("alarm") or {}), "batch_id": run.batch_id}
    candidate = {"support": data.get("support") or {}, "derived": data.get("derived") or {}}
    kinds = data.get("evidence_kinds") or {}
    index: dict[str, Any] = {}
    for evidence_id in alarm.get("evidence_ids") or []:
        meta = _cached(
            run,
            "get_evidence",
            {"evidence_id": evidence_id},
            _evidence_pred(evidence_id),
        )
        if meta is None:
            index[str(evidence_id)] = {"exists": False}
            continue
        index[str(evidence_id)] = {
            "exists": bool(meta.get("exists")),
            "kind": meta.get("kind") or (kinds.get(evidence_id) or {}).get("kind"),
        }
    answer = followup.answer("evidence_location", alarm, {}, candidate, index)
    return _from_answer(answer)


def _render_a3(run: _Run) -> AgentOutcome:
    summary = _cached(run, "get_report_summary", {})
    queue_data = _cached(run, "list_queue", {"limit": 20})
    if summary is None or queue_data is None:
        return _refused("报告字段不足，无法排序。", ("report",))
    missing = [
        key
        for key in ("review_budget", "deferred_count")
        if summary.get(key) is None
    ]
    if missing:
        return _refused("报告字段不足，无法排序。", missing)
    report = {
        "queue": list(queue_data.get("items") or []),
        "review_budget": summary.get("review_budget"),
        "deferred_count": summary.get("deferred_count"),
        "over_budget": summary.get("over_budget"),
        "suggestion": summary.get("suggestion"),
    }
    answer = followup.answer("priority", {"batch_id": run.batch_id}, report)
    return _from_answer(answer)


def _render_a4(run: _Run) -> AgentOutcome:
    target = _cached(
        run, "get_alarm", {"alarm_id": run.alarm_id}, _alarm_pred(run.alarm_id)
    )
    if target is None:
        return _refused("证据不足，无法对比。", ("alarm",))
    target_alarm = target.get("alarm") or {}
    target_codes = list(target_alarm.get("reason_codes") or [])
    target_boxes = _boxes(target.get("support") or {})
    target_iou = (
        iou(target_boxes["vi"], target_boxes["ir"])
        if "vi" in target_boxes and "ir" in target_boxes
        else None
    )
    similar = _cached(
        run,
        "find_similar",
        {"alarm_id": run.alarm_id, "limit": 3},
        lambda item: item.get("alarm_id") == run.alarm_id,
    )
    if similar is None:
        return _refused("证据不足，无法对比。", ("similar",))
    items = list(similar.get("items") or [])
    head = (
        f"当前 {run.alarm_id}（{_level(target_alarm.get('level'))}，"
        f"{_rules(target_codes)}）。"
    )
    if not items:
        return AgentOutcome(
            head + "同批没有相似告警。",
            refs=(AnswerRef("queue", run.alarm_id),),
        )
    segments: list[str] = []
    refs: list[AnswerRef] = []
    for item in items:
        other_id = str(item.get("id") or "")
        other = _cached(
            run, "get_alarm", {"alarm_id": other_id}, _alarm_pred(other_id)
        )
        other_alarm = (other or {}).get("alarm") or item
        other_codes = list(other_alarm.get("reason_codes") or item.get("reason_codes") or [])
        evidence_ids = [
            str(eid) for eid in (other_alarm.get("evidence_ids") or [])
        ]
        detail = (
            f"{other_id}（{_level(other_alarm.get('level'))}，{_rules(other_codes)}"
        )
        other_boxes = _boxes((other or {}).get("support") or {})
        if (
            target_iou is not None
            and "vi" in other_boxes
            and "ir" in other_boxes
        ):
            other_iou = iou(other_boxes["vi"], other_boxes["ir"])
            detail += f"，IoU {other_iou:.2f}（当前 {target_iou:.2f}）"
        if evidence_ids:
            detail += f"，证据 {'、'.join(evidence_ids)}"
        detail += "）"
        segments.append(detail)
        refs.append(AnswerRef("queue", other_id))
        refs.extend(AnswerRef("evidence", eid) for eid in evidence_ids)
    return AgentOutcome(head + "相似：" + "；".join(segments) + "。", refs=tuple(refs))


def _render_a5(run: _Run) -> AgentOutcome:
    reviews = _cached(
        run,
        "list_reviews",
        {"alarm_id": run.alarm_id},
        lambda item: item.get("alarm_id") == run.alarm_id,
    )
    if reviews is None:
        return _refused("证据不足，无法给出复核记录。", ("reviews",))
    items = list(reviews.get("items") or [])
    if not items:
        return AgentOutcome("没有复核记录。")
    parts: list[str] = []
    refs: list[AnswerRef] = []
    for item in items:
        verdict = VERDICT_LABELS.get(str(item.get("verdict")), str(item.get("verdict")))
        parts.append(
            f"版本 v{int(item.get('report_version') or 0)}：{verdict}，"
            f"复核人 {item.get('reviewer') or '未填写'}，"
            f"备注 {item.get('note') or '无'}，"
            f"时间 {item.get('created_at') or '未知'}"
        )
        if item.get("id"):
            refs.append(AnswerRef("review", str(item["id"])))
    return AgentOutcome("；".join(parts) + "。", refs=tuple(refs))


_RENDERERS: dict[str, Callable[[_Run], AgentOutcome]] = {
    "A1": _render_a1,
    "A2": _render_a2,
    "A3": _render_a3,
    "A4": _render_a4,
    "A5": _render_a5,
}


def _from_answer(answer: Answer) -> AgentOutcome:
    return AgentOutcome(
        answer.answer,
        refs=answer.refs,
        refused=answer.refused,
        missing=answer.missing,
    )


def run_agent(
    question: str,
    *,
    batch_id: str,
    alarm_id: str,
    toolbox: AgentToolbox,
    planner: Planner | None,
    fixed_fallback: Callable[[str], Answer | None],
    max_steps: int = MAX_STEPS,
    total_budget: float = TOTAL_BUDGET,
) -> AgentOutcome:
    trace_id = uuid.uuid4().hex
    run = _Run(toolbox=toolbox, batch_id=batch_id, alarm_id=alarm_id)
    start = time.monotonic()

    def degrade() -> AgentOutcome:
        fixed = fixed_fallback(question)
        if fixed is not None:
            return AgentOutcome(
                fixed.answer,
                refs=fixed.refs,
                refused=fixed.refused,
                missing=fixed.missing,
                degraded=True,
                fallback="fixed",
                steps=tuple(run.steps),
                trace_id=trace_id,
            )
        return AgentOutcome(
            UNAVAILABLE_TEXT,
            refused=True,
            missing=("agent_unavailable",),
            degraded=True,
            fallback=None,
            steps=tuple(run.steps),
            trace_id=trace_id,
        )

    if planner is None:
        return degrade()

    context: list[dict[str, Any]] = []
    tool_calls = 0
    while True:
        if time.monotonic() - start > total_budget:
            return degrade()
        try:
            decision = planner.plan(question, context)
        except Exception:  # noqa: BLE001 - 任何模型/网络异常都按降级处理
            return degrade()
        if time.monotonic() - start > total_budget:
            return degrade()
        if not isinstance(decision, Mapping):
            return degrade()
        action = decision.get("action")
        if action == "tool":
            if tool_calls >= max_steps:
                return degrade()
            name = decision.get("tool")
            args = decision.get("args") or {}
            if name not in toolbox.names() or not isinstance(args, Mapping):
                return degrade()
            response = toolbox.call(str(name), dict(args))
            ok = bool(response.get("ok"))
            run.steps.append(
                AgentStep(
                    str(name),
                    dict(args),
                    ok,
                    None if ok else response.get("error"),
                )
            )
            tool_calls += 1
            data = response.get("data") if ok else None
            if ok and isinstance(data, dict):
                run.results.setdefault(str(name), []).append(data)
            context.append(
                {
                    "tool": name,
                    "args": dict(args),
                    "ok": ok,
                    "error": response.get("error"),
                    "data": data,
                }
            )
            if tool_calls >= max_steps:
                context.append(
                    {
                        "force_answer": True,
                        "message": "工具调用次数已用尽，请直接选择回答模板或拒答。",
                    }
                )
            continue
        if action == "answer":
            template = decision.get("template")
            if template not in TEMPLATES:
                return degrade()
            refs_raw = decision.get("refs") or []
            if not isinstance(refs_raw, list) or not all(
                isinstance(item, str) for item in refs_raw
            ):
                return degrade()
            allowed: set[str] = set()
            for tool_results in run.results.values():
                allowed |= _collect_ids(tool_results)
            for data in run.results.get("get_alarm", []):
                for code in (data.get("alarm") or {}).get("reason_codes") or []:
                    info = followup.REASONS.get(str(code))
                    if info:
                        allowed.add(info[0])
            if any(ref not in allowed for ref in refs_raw):
                return degrade()
            rendered = _RENDERERS[template](run)
            return AgentOutcome(
                rendered.answer,
                refs=rendered.refs,
                refused=rendered.refused,
                missing=rendered.missing,
                degraded=False,
                fallback=None,
                steps=tuple(run.steps),
                trace_id=trace_id,
            )
        if action == "refuse":
            reason = decision.get("reason")
            if reason == "out_of_scope":
                return AgentOutcome(
                    OUT_OF_SCOPE_TEXT,
                    refused=True,
                    missing=("supported_questions",),
                    steps=tuple(run.steps),
                    trace_id=trace_id,
                )
            return AgentOutcome(
                INSUFFICIENT_TEXT,
                refused=True,
                missing=("insufficient_evidence",),
                steps=tuple(run.steps),
                trace_id=trace_id,
            )
        return degrade()


_PROMPT_HEADER = """你是夜瞳 NightLens 的研判助手。你只能使用给定的只读工具，
或从 A1-A5 五个模板中选择一个回答。不要编造事实，不要修改任何结论。

可用工具：
- get_alarm {"alarm_id": "..."}：告警等级、规则码、证据 id、框坐标
- get_evidence {"evidence_id": "..."}：证据类型、是否存在、地址
- get_report_summary {}：分级计数、复核预算、推迟条数
- list_queue {"limit": 1..20}：复核队列前 N 条
- find_similar {"alarm_id": "...", "limit": 1..3}：同批相似告警
- list_reviews {"alarm_id": "..."}：复核历史

回答模板：
A1 定级依据；A2 证据位置；A3 处置优先级；A4 相似对比；A5 复核历史。

只输出一个 JSON 对象，不要输出其他文字。格式三选一：
{"action": "tool", "tool": "<工具名>", "args": {...}}
{"action": "answer", "template": "A1"|"A2"|"A3"|"A4"|"A5", "refs": ["<id>", ...]}
{"action": "refuse", "reason": "out_of_scope"|"insufficient_evidence"}
"""


def build_agent_prompt(
    question: str, context: Sequence[Mapping[str, Any]]
) -> str:
    return (
        _PROMPT_HEADER
        + f"\n问题：{question}\n"
        + "已获得的工具结果（JSON）："
        + json.dumps(list(context), ensure_ascii=False, sort_keys=True)
        + "\n请输出下一步 JSON："
    )


def parse_agent_decision(text: str) -> Mapping[str, Any]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end < start:
        raise PlannerError("model output is not a JSON object")
    try:
        payload = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise PlannerError(f"invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise PlannerError("model output must be a JSON object")
    return payload


class OllamaPlanner:
    """调用本机 Ollama 纯文本模型；不联网、不自动拉模型。"""

    def __init__(
        self,
        model: str | None = None,
        url: str = AGENT_OLLAMA_URL,
        timeout: float = STEP_TIMEOUT,
    ) -> None:
        self.model = model or os.environ.get(AGENT_MODEL_ENV, DEFAULT_AGENT_MODEL)
        self.url = url
        self.timeout = timeout

    def plan(
        self, question: str, context: Sequence[Mapping[str, Any]]
    ) -> Mapping[str, Any]:
        if not self.url.startswith(("http://127.0.0.1:", "http://localhost:")):
            raise PlannerError("agent planner must use a local Ollama URL")
        payload = {
            "model": self.model,
            "prompt": build_agent_prompt(question, context),
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise PlannerError(str(exc)) from exc
        text = body.get("response") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise PlannerError("ollama response missing text")
        return parse_agent_decision(text)


__all__ = [
    "AGENT_MODEL_ENV",
    "DEFAULT_AGENT_MODEL",
    "MAX_STEPS",
    "OUT_OF_SCOPE_TEXT",
    "TEMPLATES",
    "TOTAL_BUDGET",
    "UNAVAILABLE_TEXT",
    "AgentOutcome",
    "AgentStep",
    "OllamaPlanner",
    "Planner",
    "PlannerError",
    "build_agent_prompt",
    "map_fixed_kind",
    "parse_agent_decision",
    "run_agent",
]
