"""HTTP 层：批次证据读取、定级、简报与复核回写。"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from nightlens.evidence import EvidenceStore
from nightlens.review import InvalidVerdictError
from nightlens.store import (
    AlarmNotFound,
    BatchNotFound,
    BatchStore,
    ReportNotFound,
)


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


LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def validate_host(host: str) -> str:
    """P0 只允许本机访问，不允许 0.0.0.0 暴露到局域网。"""
    if host not in LOOPBACK_HOSTS:
        raise ValueError(f"HTTP service must bind loopback, got {host!r}")
    return host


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
    args = parser.parse_args(argv)

    try:
        host = validate_host(args.host)
        roots = parse_batch_roots(args.batch_root)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    store = BatchStore(args.state)
    app = create_app(roots, store)
    import uvicorn

    uvicorn.run(app, host=host, port=args.port)
    return 0


def create_app(
    batches: EvidenceCatalog | Mapping[str, Path],
    store: BatchStore,
) -> FastAPI:
    catalog = batches if isinstance(batches, EvidenceCatalog) else EvidenceCatalog(batches)
    app = FastAPI(title="NightLens API", version="0.1.0")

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

    return app


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

