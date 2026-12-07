"""任务与条目的 SQLite 状态机（D-005）：单 worker，WAL，无 running 条目态。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

JOB_STATUSES = ("queued", "running", "done", "partial", "failed")
ITEM_STATUSES = ("pending", "ok", "degraded", "skipped", "failed")


class JobNotFound(LookupError):
    """任务不存在。"""


class JobExists(ValueError):
    """任务 ID 重复。"""


class NoItems(ValueError):
    """没有可执行条目，不允许落一个空任务。"""


@dataclass(frozen=True)
class Job:
    job_id: str
    batch_id: str
    input_dir: str
    config: dict[str, Any]
    status: str
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None


@dataclass(frozen=True)
class JobItem:
    item_id: int
    job_id: str
    clip_id: str
    node: str
    payload: dict[str, Any]
    status: str = "pending"
    attempt: int = 0
    error: str | None = None
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class JobProgress:
    total: int
    pending: int
    ok: int
    degraded: int
    skipped: int
    failed: int
    completed: int
    percent: int


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    input_dir TEXT NOT NULL,
    config_json TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS job_items (
    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    clip_id TEXT NOT NULL,
    node TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempt INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE (job_id, clip_id, node)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JobStore:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            if self.path != ":memory:":
                conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def create_job(
        self,
        batch_id: str,
        input_dir: str,
        items: Sequence[tuple[str, str, dict[str, Any]]],
        *,
        config: dict[str, Any] | None = None,
        job_id: str | None = None,
        created_at: str | None = None,
    ) -> Job:
        if not items:
            raise NoItems("job must contain at least one item")
        job_id = job_id or f"J-{uuid.uuid4().hex[:12]}"
        created_at = created_at or _now()
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO jobs VALUES (?, ?, ?, ?, 'queued', ?, NULL, NULL)",
                    (
                        job_id,
                        batch_id,
                        input_dir,
                        json.dumps(config or {}, ensure_ascii=False),
                        created_at,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise JobExists(job_id) from exc
            conn.executemany(
                "INSERT INTO job_items (job_id, clip_id, node, payload_json) "
                "VALUES (?, ?, ?, ?)",
                [
                    (job_id, clip_id, node, json.dumps(payload, ensure_ascii=False))
                    for clip_id, node, payload in items
                ],
            )
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> Job:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        if row is None:
            raise JobNotFound(job_id)
        return self._to_job(row)

    def list_jobs(self) -> tuple[Job, ...]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC, job_id DESC"
            ).fetchall()
        return tuple(self._to_job(row) for row in rows)

    def items(self, job_id: str) -> tuple[JobItem, ...]:
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone() is None:
                raise JobNotFound(job_id)
            rows = conn.execute(
                "SELECT * FROM job_items WHERE job_id = ? ORDER BY item_id",
                (job_id,),
            ).fetchall()
        return tuple(self._to_item(row) for row in rows)

    def mark_running(self, job_id: str) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise JobNotFound(job_id)
            conn.execute(
                "UPDATE jobs SET status = 'running', "
                "started_at = COALESCE(started_at, ?) WHERE job_id = ?",
                (_now(), job_id),
            )

    def claim_item(self, job_id: str, *, max_attempts: int) -> JobItem | None:
        """取第一条 pending 且未达重试上限的条目；claim 即 attempt+1。"""
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone() is None:
                raise JobNotFound(job_id)
            row = conn.execute(
                "SELECT * FROM job_items WHERE job_id = ? AND status = 'pending' "
                "AND attempt < ? ORDER BY item_id LIMIT 1",
                (job_id, max_attempts),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE job_items SET attempt = attempt + 1 WHERE item_id = ?",
                (row["item_id"],),
            )
            conn.execute(
                "UPDATE jobs SET status = 'running', "
                "started_at = COALESCE(started_at, ?) WHERE job_id = ? "
                "AND status = 'queued'",
                (_now(), job_id),
            )
            updated = conn.execute(
                "SELECT * FROM job_items WHERE item_id = ?", (row["item_id"],)
            ).fetchone()
        return self._to_item(updated)

    def finish_item(
        self,
        item_id: int,
        *,
        status: str,
        error: str | None = None,
        evidence_ids: Sequence[str] = (),
        max_attempts: int,
    ) -> JobItem:
        if status not in ITEM_STATUSES or status == "pending":
            raise ValueError(f"invalid item result status {status!r}")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM job_items WHERE item_id = ?", (item_id,)
            ).fetchone()
            if row is None:
                raise LookupError(item_id)
            next_status = status
            if (
                status == "failed"
                and row["attempt"] < max_attempts
            ):
                next_status = "pending"
            if next_status == "failed" and not error:
                error = "failed"
            conn.execute(
                "UPDATE job_items SET status = ?, error = ?, evidence_json = ? "
                "WHERE item_id = ?",
                (
                    next_status,
                    error,
                    json.dumps(list(evidence_ids), ensure_ascii=False),
                    item_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM job_items WHERE item_id = ?", (item_id,)
            ).fetchone()
        return self._to_item(updated)

    def finalize(self, job_id: str) -> str:
        """按条目结果聚合 job 终态：done / partial / failed。"""
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone() is None:
                raise JobNotFound(job_id)
            statuses = [
                row["status"]
                for row in conn.execute(
                    "SELECT status FROM job_items WHERE job_id = ?", (job_id,)
                ).fetchall()
            ]
            if not statuses or all(status == "failed" for status in statuses):
                final = "failed"
            elif any(status == "failed" for status in statuses):
                final = "partial"
            else:
                final = "done"
            conn.execute(
                "UPDATE jobs SET status = ?, finished_at = ? WHERE job_id = ?",
                (final, _now(), job_id),
            )
        return final

    def progress(self, job_id: str) -> JobProgress:
        self.get_job(job_id)
        counts = dict.fromkeys(ITEM_STATUSES, 0)
        with self._connect() as conn:
            for row in conn.execute(
                "SELECT status, COUNT(*) AS count FROM job_items "
                "WHERE job_id = ? GROUP BY status",
                (job_id,),
            ).fetchall():
                counts[row["status"]] = int(row["count"])
        total = sum(counts.values())
        completed = total - counts["pending"]
        percent = round(completed * 100 / total) if total else 0
        return JobProgress(
            total=total,
            pending=counts["pending"],
            ok=counts["ok"],
            degraded=counts["degraded"],
            skipped=counts["skipped"],
            failed=counts["failed"],
            completed=completed,
            percent=percent,
        )

    def recover(self) -> int:
        """worker 启动时把崩溃遗留的 running job 改回 queued。"""
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE jobs SET status = 'queued', started_at = NULL, "
                "finished_at = NULL WHERE status = 'running'"
            )
            return int(cursor.rowcount)

    @staticmethod
    def _to_job(row: sqlite3.Row) -> Job:
        return Job(
            job_id=row["job_id"],
            batch_id=row["batch_id"],
            input_dir=row["input_dir"],
            config=json.loads(row["config_json"]),
            status=row["status"],
            created_at=row["created_at"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
        )

    @staticmethod
    def _to_item(row: sqlite3.Row) -> JobItem:
        return JobItem(
            item_id=row["item_id"],
            job_id=row["job_id"],
            clip_id=row["clip_id"],
            node=row["node"],
            payload=json.loads(row["payload_json"]),
            status=row["status"],
            attempt=row["attempt"],
            error=row["error"],
            evidence_ids=tuple(json.loads(row["evidence_json"])),
        )
