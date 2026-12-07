"""单进程 worker：claim → 执行工具 → 记录结果 → finalize。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from nightlens.jobs import Job, JobItem, JobProgress, JobStore

ItemStatus = Literal["ok", "degraded", "skipped", "failed"]


class JobBusy(RuntimeError):
    """同一 job 已有 worker 在跑。"""


@dataclass(frozen=True)
class ToolResult:
    status: ItemStatus
    evidence_ids: tuple[str, ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class ItemContext:
    job: Job
    item: JobItem
    config: dict[str, object]


Tool = Callable[[ItemContext], ToolResult]


@dataclass(frozen=True)
class JobRunResult:
    job_id: str
    status: str
    progress: JobProgress


class ToolRegistry:
    def __init__(self, tools: Mapping[str, Tool] | None = None) -> None:
        self._tools = dict(tools or {})

    def register(self, node: str, tool: Tool) -> None:
        self._tools[node] = tool

    def get(self, node: str) -> Tool | None:
        return self._tools.get(node)

    def nodes(self) -> tuple[str, ...]:
        return tuple(sorted(self._tools))


def check_pair(context: ItemContext) -> ToolResult:
    """确认 VI/IR 两路文件都在；不读像素，不产生证据。"""
    for side in ("vi", "ir"):
        raw = context.item.payload.get(side)
        if not raw:
            return ToolResult("failed", error=f"missing_{side}")
        path = Path(str(raw))
        if not path.is_absolute():
            path = Path(context.job.input_dir) / path
        if not path.is_file():
            return ToolResult("failed", error=f"{side}_not_found")
    return ToolResult("ok")


def default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register("check_pair", check_pair)
    return registry


class Worker:
    def __init__(
        self,
        store: JobStore,
        registry: ToolRegistry | None = None,
        *,
        max_attempts: int = 2,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self.store = store
        self.registry = registry or default_registry()
        self.max_attempts = max_attempts

    def start(self) -> int:
        """进程启动：把崩溃遗留的 running job 改回 queued。"""
        return self.store.recover()

    def run(self, job_id: str) -> JobRunResult:
        job = self.store.get_job(job_id)
        if job.status == "running":
            raise JobBusy(job_id)
        if job.status in ("done", "partial", "failed"):
            return JobRunResult(job_id, job.status, self.store.progress(job_id))

        self.store.mark_running(job_id)
        while True:
            item = self.store.claim_item(job_id, max_attempts=self.max_attempts)
            if item is None:
                break
            tool = self.registry.get(item.node)
            if tool is None:
                result = ToolResult("failed", error="tool_unavailable")
            else:
                try:
                    result = tool(ItemContext(job, item, job.config))
                except Exception as exc:  # noqa: BLE001 - 工具异常必须落成 failed
                    result = ToolResult(
                        "failed", error=f"{type(exc).__name__}: {exc}"
                    )
            self.store.finish_item(
                item.item_id,
                status=result.status,
                error=result.error,
                evidence_ids=result.evidence_ids,
                max_attempts=self.max_attempts,
            )

        final = self.store.finalize(job_id)
        return JobRunResult(job_id, final, self.store.progress(job_id))
