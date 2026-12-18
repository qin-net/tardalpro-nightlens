"""HTTP 层：批次证据读取、定级、简报与复核回写。"""

from __future__ import annotations

import argparse
import hmac
import re
import sys
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.responses import Response

from nightlens.agent import OllamaPlanner, Planner, map_fixed_kind, run_agent
from nightlens.agent_tools import AgentToolbox
from nightlens.evidence import EvidenceNotFound, EvidenceStore
from nightlens.followup import QUESTION_KINDS
from nightlens.followup import answer as answer_question
from nightlens.ingest import scan_pairs
from nightlens.jobs import JobNotFound, JobStore, NoItems
from nightlens.review import InvalidVerdictError
from nightlens.store import (
    AlarmNotFound,
    BatchNotFound,
    BatchStore,
    MarkdownUnavailable,
    ReportNotFound,
)
from nightlens.worker import JobBusy, ToolRegistry, Worker, default_registry


class UnknownBatch(LookupError):
    """请求的 batch 不在当前进程登记表里。"""


class EvidenceCatalog:
    """把 batch_id 映射到受限目录；batch_id 不参与路径拼接。"""

    def __init__(self, roots: Mapping[str, Path]) -> None:
        self._stores = {
            batch_id: EvidenceStore(root) for batch_id, root in roots.items()
        }

    def resolve(self, batch_id: str, evidence_id: str) -> Path:
        store = self._stores.get(batch_id)
        if store is None:
            raise UnknownBatch(batch_id)
        return store.resolve(evidence_id)


class ReviewIn(BaseModel):
    verdict: str
    note: str = ""
    reviewer: str = ""


class AskIn(BaseModel):
    question: str


class AgentAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=200)


class JobIn(BaseModel):
    batch_id: str
    input_dir: str
    nodes: list[str] = Field(default_factory=lambda: ["check_pair"])
    max_attempts: int = Field(default=2, ge=1)
    config: dict[str, Any] = Field(default_factory=dict)


_UNSET_PLANNER = object()
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
LAN_BIND_HOST = "0.0.0.0"
GRADE_PATH = re.compile(r"^/api/v1/batches/[^/]+/grade/?$")
DEFAULT_WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def validate_host(host: str, token: str | None = None) -> str:
    """默认只允许本机；局域网监听必须同时提供一次性 token。"""
    if host in LOOPBACK_HOSTS:
        return host
    if host == LAN_BIND_HOST:
        if not token or not token.strip():
            raise ValueError("binding 0.0.0.0 requires a non-empty --token")
        return host
    raise ValueError(
        f"HTTP service must bind loopback or 0.0.0.0 with --token, got {host!r}"
    )


def parse_batch_roots(values: Sequence[str]) -> dict[str, Path]:
    roots: dict[str, Path] = {}
    for value in values:
        batch_id, separator, raw_path = value.partition("=")
        if not separator or not batch_id or not raw_path:
            raise ValueError(f"batch root must look like B1=/path/to/evidence, got {value!r}")
        roots[batch_id] = Path(raw_path)
    return roots


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nightlens.api")
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--batch-root", action="append", default=[])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--token",
        default=None,
        help="one-shot access token; required when --host is 0.0.0.0",
    )
    parser.add_argument(
        "--allow-lan",
        action="store_true",
        help="allow LAN clients (implied by --host 0.0.0.0)",
    )
    args = parser.parse_args(argv)

    token = args.token.strip() if args.token is not None else None
    if not token:
        token = None
    try:
        host = validate_host(args.host, token=token)
        roots = parse_batch_roots(args.batch_root)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    store = BatchStore(args.state)
    jobs = JobStore(args.state)
    Worker(jobs).start()
    app = create_app(roots, store, job_store=jobs, auth_token=token)
    print(f"NightLens API listening on http://{host}:{args.port}", file=sys.stderr)
    if token is not None:
        print(f"access token: {token}", file=sys.stderr)
    import uvicorn

    uvicorn.run(app, host=host, port=args.port)
    return 0


def create_app(
    batches: EvidenceCatalog | Mapping[str, Path],
    store: BatchStore,
    *,
    web_dir: Path | None = None,
    job_store: JobStore | None = None,
    registry: ToolRegistry | None = None,
    auth_token: str | None = None,
    planner: Planner | None | object = _UNSET_PLANNER,
) -> FastAPI:
    catalog = batches if isinstance(batches, EvidenceCatalog) else EvidenceCatalog(batches)
    agent_planner: Planner | None = (
        OllamaPlanner() if planner is _UNSET_PLANNER else planner  # type: ignore[assignment]
    )
    app = FastAPI(title="NightLens API", version="0.1.0")
    static_dir = Path(web_dir) if web_dir is not None else DEFAULT_WEB_DIR

    if auth_token:
        expected = auth_token.encode("utf-8")

        @app.middleware("http")
        async def require_token(
            request: Request,
            call_next: Callable[[Request], Awaitable[Response]],
        ) -> Response:
            path = request.url.path
            if path == "/api/v1" or path.startswith("/api/v1/"):
                header = request.headers.get("authorization", "")
                scheme, _, supplied = header.partition(" ")
                valid = (
                    scheme.lower() == "bearer"
                    and bool(supplied)
                    and hmac.compare_digest(supplied.encode("utf-8"), expected)
                )
                if not valid:
                    return JSONResponse(
                        {"detail": "unauthorized"}, status_code=401
                    )
                # 访问码只用于复核；定级仍只在演示机本机执行。
                if request.method == "POST" and GRADE_PATH.match(path):
                    return JSONResponse({"detail": "forbidden"}, status_code=403)
            return await call_next(request)

    @app.get(
        "/api/v1/batches/{batch_id}/evidence/{evidence_id}",
        response_class=FileResponse,
    )
    def get_evidence(batch_id: str, evidence_id: str) -> FileResponse:
        try:
            path = catalog.resolve(batch_id, evidence_id)
        except LookupError as exc:
            # 未知批次与非法 id 统一 404，避免泄露批次是否存在。
            raise HTTPException(status_code=404, detail="evidence_not_found") from exc
        return FileResponse(path, media_type="image/png")

    @app.post("/api/v1/batches/{batch_id}/grade")
    def post_grade(batch_id: str, budget: int = Query(20, ge=1)) -> dict[str, Any]:
        try:
            summary = store.grade(batch_id, budget=budget)
        except BatchNotFound as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc
        except ValueError as exc:
            # derived.fused 无独立源、n_independent 与 support 不一致等脏候选。
            raise HTTPException(status_code=422, detail="invalid_candidate") from exc
        return {
            "counts": summary.counts,
            "queue": [asdict(card) for card in summary.queue],
            "over_budget": summary.over_budget,
            "suggestion": summary.suggestion,
            "report_version": summary.report_version,
        }

    @app.get("/api/v1/batches/{batch_id}/report")
    def get_report(batch_id: str, version: int | None = None) -> dict[str, Any]:
        try:
            return store.report(batch_id, version=version)
        except BatchNotFound as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc
        except ReportNotFound as exc:
            raise HTTPException(status_code=404, detail="report_not_found") from exc

    @app.get("/api/v1/batches/{batch_id}/report.md", response_class=PlainTextResponse)
    def get_report_markdown(
        batch_id: str, version: int | None = None
    ) -> PlainTextResponse:
        try:
            text = store.report_markdown(batch_id, version=version)
        except BatchNotFound as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc
        except ReportNotFound as exc:
            raise HTTPException(status_code=404, detail="report_not_found") from exc
        except MarkdownUnavailable as exc:
            raise HTTPException(
                status_code=404, detail="markdown_unavailable"
            ) from exc
        return PlainTextResponse(text, media_type="text/markdown; charset=utf-8")

    @app.get("/api/v1/batches")
    def get_batches() -> dict[str, Any]:
        return {"batches": [asdict(batch) for batch in store.list_batches()]}

    @app.get("/api/v1/batches/{batch_id}/alarms/{alarm_id}")
    def get_alarm(batch_id: str, alarm_id: str) -> dict[str, Any]:
        try:
            detail = store.alarm_detail(batch_id, alarm_id)
        except BatchNotFound as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc
        except AlarmNotFound as exc:
            raise HTTPException(status_code=404, detail="alarm_not_found") from exc
        return {"alarm": detail.alarm, "candidates": list(detail.candidates)}

    def _load_alarm_context(
        batch_id: str, alarm_id: str
    ) -> tuple[dict[str, Any], dict[str, Any], Any]:
        try:
            report = store.report(batch_id)
        except BatchNotFound as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc
        except ReportNotFound as exc:
            raise HTTPException(status_code=404, detail="report_not_found") from exc
        card = next(
            (
                item
                for item in report.get("queue", [])
                if item.get("id") == alarm_id
            ),
            None,
        )
        if card is None:
            raise HTTPException(status_code=404, detail="alarm_not_found")
        try:
            detail = store.alarm_detail(batch_id, alarm_id)
        except AlarmNotFound as exc:
            raise HTTPException(status_code=404, detail="alarm_not_found") from exc
        return report, card, detail

    def _fixed_answer(
        batch_id: str,
        kind: str,
        report: dict[str, Any],
        card: dict[str, Any],
        detail: Any,
    ) -> Any:
        candidate = detail.candidates[0] if detail.candidates else None
        evidence_map = (candidate or {}).get("evidence") or {}
        id_to_kind = {
            str(evidence_id): kind_name
            for kind_name, evidence_id in evidence_map.items()
            if evidence_id
        }
        evidence_index: dict[str, dict[str, Any]] = {}
        for evidence_id in card.get("evidence_ids") or []:
            try:
                catalog.resolve(batch_id, str(evidence_id))
            except (UnknownBatch, EvidenceNotFound):
                evidence_index[str(evidence_id)] = {"exists": False}
            else:
                evidence_index[str(evidence_id)] = {
                    "exists": True,
                    "kind": id_to_kind.get(str(evidence_id), "crop"),
                }
        alarm = {**card, "batch_id": batch_id}
        return answer_question(kind, alarm, report, candidate, evidence_index)

    @app.post("/api/v1/batches/{batch_id}/alarms/{alarm_id}/ask")
    def post_ask(
        batch_id: str, alarm_id: str, body: AskIn
    ) -> dict[str, Any]:
        if body.question not in QUESTION_KINDS:
            raise HTTPException(status_code=422, detail="unknown_question")
        report, card, detail = _load_alarm_context(batch_id, alarm_id)
        return asdict(_fixed_answer(batch_id, body.question, report, card, detail))

    @app.post("/api/v1/batches/{batch_id}/alarms/{alarm_id}/agent")
    def post_agent(
        batch_id: str, alarm_id: str, body: AgentAskIn
    ) -> dict[str, Any]:
        question = body.question.strip()
        if not question:
            raise HTTPException(status_code=422, detail="empty_question")
        report, card, detail = _load_alarm_context(batch_id, alarm_id)

        def fixed_fallback(text: str) -> Any | None:
            kind = map_fixed_kind(text)
            if kind is None:
                return None
            return _fixed_answer(batch_id, kind, report, card, detail)

        def evidence_exists(evidence_id: str) -> bool:
            try:
                catalog.resolve(batch_id, evidence_id)
            except (UnknownBatch, EvidenceNotFound):
                return False
            return True

        toolbox = AgentToolbox(store, batch_id, evidence_exists=evidence_exists)
        outcome = run_agent(
            question,
            batch_id=batch_id,
            alarm_id=alarm_id,
            toolbox=toolbox,
            planner=agent_planner,
            fixed_fallback=fixed_fallback,
        )
        refs = [asdict(ref) for ref in outcome.refs]
        steps = [asdict(step) for step in outcome.steps]
        store.add_agent_trace(
            trace_id=outcome.trace_id,
            batch_id=batch_id,
            alarm_id=alarm_id,
            question=question,
            steps=steps,
            refs=refs,
            refused=outcome.refused,
            degraded=outcome.degraded,
            fallback=outcome.fallback,
        )
        return {
            "answer": outcome.answer,
            "refs": refs,
            "refused": outcome.refused,
            "missing": list(outcome.missing),
            "degraded": outcome.degraded,
            "fallback": outcome.fallback,
            "steps": steps,
            "trace_id": outcome.trace_id,
        }

    @app.get("/api/v1/batches/{batch_id}/alarms/{alarm_id}/agent/traces")
    def get_agent_traces(
        batch_id: str,
        alarm_id: str,
        limit: int = Query(20, ge=1, le=100),
    ) -> dict[str, Any]:
        try:
            store.alarm_detail(batch_id, alarm_id)
        except BatchNotFound as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc
        except AlarmNotFound as exc:
            raise HTTPException(status_code=404, detail="alarm_not_found") from exc
        traces = store.agent_traces(batch_id, alarm_id, limit=limit)
        return {"traces": [asdict(trace) for trace in traces]}

    @app.get("/api/v1/batches/{batch_id}/reviews")
    def get_batch_reviews(batch_id: str) -> dict[str, Any]:
        try:
            reviews = store.reviews_for_batch(batch_id)
        except BatchNotFound as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc
        return {"reviews": [asdict(review) for review in reviews]}

    @app.get("/api/v1/alarms/{alarm_id}")
    def get_alarm_by_id(alarm_id: str) -> dict[str, Any]:
        try:
            detail = store.alarm_detail_by_id(alarm_id)
        except AlarmNotFound as exc:
            raise HTTPException(status_code=404, detail="alarm_not_found") from exc
        return {"alarm": detail.alarm, "candidates": list(detail.candidates)}

    @app.get("/api/v1/alarms/{alarm_id}/reviews")
    def get_alarm_reviews(alarm_id: str) -> dict[str, Any]:
        try:
            reviews = store.reviews_for_alarm(alarm_id)
        except AlarmNotFound as exc:
            raise HTTPException(status_code=404, detail="alarm_not_found") from exc
        return {"reviews": [asdict(review) for review in reviews]}

    @app.post("/api/v1/alarms/{alarm_id}/review")
    def post_review(alarm_id: str, body: ReviewIn) -> dict[str, Any]:
        try:
            outcome = store.review(
                alarm_id,
                body.verdict,
                note=body.note,
                reviewer=body.reviewer,
            )
        except AlarmNotFound as exc:
            raise HTTPException(status_code=404, detail="candidate_not_found") from exc
        except InvalidVerdictError as exc:
            raise HTTPException(status_code=422, detail="invalid_verdict") from exc
        return asdict(outcome)

    if job_store is not None:
        tool_registry = registry or default_registry()

        def job_payload(job: Any, *, with_counts: bool = False) -> dict[str, Any]:
            progress = job_store.progress(job.job_id)
            payload = asdict(job)
            payload["progress"] = asdict(progress)
            if with_counts:
                payload["counts"] = {
                    "pending": progress.pending,
                    "ok": progress.ok,
                    "degraded": progress.degraded,
                    "skipped": progress.skipped,
                    "failed": progress.failed,
                }
            return payload

        @app.post("/api/v1/jobs")
        def post_job(body: JobIn) -> dict[str, Any]:
            if not store.batch_exists(body.batch_id):
                raise HTTPException(status_code=404, detail="batch_not_found")
            nodes = list(dict.fromkeys(body.nodes))
            if not nodes or any(node not in tool_registry.nodes() for node in nodes):
                raise HTTPException(status_code=422, detail="invalid_node")
            try:
                scan = scan_pairs(Path(body.input_dir))
            except (NotADirectoryError, OSError) as exc:
                raise HTTPException(status_code=422, detail="no_pairs") from exc
            if not scan.pairs:
                raise HTTPException(status_code=422, detail="no_pairs")
            items = [
                (
                    pair.clip_id,
                    node,
                    {"vi": pair.vi_path.name, "ir": pair.ir_path.name},
                )
                for pair in scan.pairs
                for node in nodes
            ]
            config = {**body.config, "max_attempts": body.max_attempts}
            try:
                job = job_store.create_job(
                    body.batch_id, body.input_dir, items, config=config
                )
            except NoItems as exc:  # pragma: no cover - scan.pairs 已先拦住
                raise HTTPException(status_code=422, detail="no_pairs") from exc
            return {
                "job_id": job.job_id,
                "status": job.status,
                "items": [asdict(item) for item in job_store.items(job.job_id)],
            }

        @app.get("/api/v1/jobs")
        def get_jobs() -> list[dict[str, Any]]:
            return [job_payload(job) for job in job_store.list_jobs()]

        @app.get("/api/v1/jobs/{job_id}")
        def get_job(job_id: str) -> dict[str, Any]:
            try:
                job = job_store.get_job(job_id)
            except JobNotFound as exc:
                raise HTTPException(status_code=404, detail="job_not_found") from exc
            return job_payload(job, with_counts=True)

        @app.get("/api/v1/jobs/{job_id}/items")
        def get_job_items(job_id: str) -> list[dict[str, Any]]:
            try:
                return [asdict(item) for item in job_store.items(job_id)]
            except JobNotFound as exc:
                raise HTTPException(status_code=404, detail="job_not_found") from exc

        @app.post("/api/v1/jobs/{job_id}/run")
        def post_run(job_id: str) -> dict[str, Any]:
            try:
                job = job_store.get_job(job_id)
            except JobNotFound as exc:
                raise HTTPException(status_code=404, detail="job_not_found") from exc
            worker = Worker(
                job_store,
                tool_registry,
                max_attempts=int(job.config.get("max_attempts", 2)),
            )
            try:
                result = worker.run(job_id)
            except JobBusy as exc:
                raise HTTPException(status_code=409, detail="job_busy") from exc
            return {
                "job_id": result.job_id,
                "status": result.status,
                "progress": asdict(result.progress),
            }

    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/{full_path:path}", include_in_schema=False)
    def shell(full_path: str) -> FileResponse:
        # /api 与 /static 必须保持 JSON/静态语义，不能被 SPA 壳吞掉。
        if full_path.startswith(("api/", "static/")):
            raise HTTPException(status_code=404, detail="not_found")
        index = static_dir / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="web_unavailable")
        return FileResponse(index, media_type="text/html")

    return app


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

