"""批次状态存储（SQLite）：候选、告警、复核与版本化简报。

只做单进程 worker 的内置持久化（D-005）；不做任务队列。
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nightlens.grade import GradeCandidate, GradeResult
from nightlens.rank import RankItem, rank
from nightlens.report import AlarmCard, Anomaly, ReportData, render_report
from nightlens.review import VERDICTS, InvalidVerdictError, Review, regrade

LEVELS = ("high", "mid", "pending", "normal")


class BatchNotFound(LookupError):
    """批次不存在。"""


class AlarmNotFound(LookupError):
    """告警不存在。"""


class ReportNotFound(LookupError):
    """指定版本或任意版本的简报尚未生成。"""


class MarkdownUnavailable(LookupError):
    """简报已降级为仅 JSON，没有 Markdown。"""


class BatchExists(ValueError):
    """重复建批次；避免静默覆盖已有候选与复核。"""


@dataclass(frozen=True)
class CandidateRecord:
    id: str
    support: tuple[str, ...]
    q_pair: str = "ok"
    derived_fused: bool = False
    n_independent: int = 0
    vlm: str = "not_run"
    evidence_ids: tuple[str, ...] = ()
    box_area: float = 0.0
    ts: str = ""
    evidence_meta: dict[str, str] = field(default_factory=dict)
    support_meta: dict[str, dict[str, Any]] = field(default_factory=dict)

    def grade_candidate(self) -> GradeCandidate:
        boxes = []
        for source in ("vi", "ir"):
            if source not in self.support:
                continue
            meta = self.support_meta.get(source)
            if not isinstance(meta, dict):
                continue
            raw = meta.get("box")
            if not isinstance(raw, (list, tuple)) or len(raw) != 4:
                continue
            x1, y1, x2, y2 = (float(value) for value in raw)
            boxes.append((source, (x1, y1, x2, y2)))
        return GradeCandidate(
            id=self.id,
            q_pair=self.q_pair,
            support=frozenset(self.support),
            derived_fused=self.derived_fused,
            n_independent=self.n_independent,
            vlm=self.vlm,
            evidence_ids=self.evidence_ids,
            support_boxes=tuple(boxes),
        )


@dataclass(frozen=True)
class BatchSummary:
    batch_id: str
    created_at: str
    counts: dict[str, int]
    latest_version: int | None
    graded: bool


@dataclass(frozen=True)
class AlarmDetail:
    alarm: dict[str, Any]
    candidates: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class GradeSummary:
    counts: dict[str, int]
    queue: tuple[AlarmCard, ...]
    over_budget: bool
    suggestion: str | None
    report_version: int


@dataclass(frozen=True)
class ReviewOutcome:
    report_version: int
    level_after: str


@dataclass(frozen=True)
class AgentTrace:
    trace_id: str
    batch_id: str
    alarm_id: str
    question: str
    steps: tuple[dict[str, Any], ...]
    refs: tuple[dict[str, Any], ...]
    refused: bool
    degraded: bool
    fallback: str | None
    created_at: str


_SCHEMA = """
CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    manifest_ref TEXT,
    anomalies_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidates (
    batch_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL,
    q_pair TEXT NOT NULL,
    support_json TEXT NOT NULL,
    derived_fused INTEGER NOT NULL,
    n_independent INTEGER NOT NULL,
    vlm TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    evidence_meta_json TEXT NOT NULL DEFAULT '{}',
    support_meta_json TEXT NOT NULL DEFAULT '{}',
    box_area REAL NOT NULL DEFAULT 0,
    ts TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (batch_id, candidate_id)
);
CREATE TABLE IF NOT EXISTS alarms (
    alarm_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL,
    level TEXT NOT NULL,
    rank INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reviews (
    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    alarm_id TEXT NOT NULL,
    verdict TEXT NOT NULL,
    note TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    created_at TEXT NOT NULL,
    report_version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reports (
    batch_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    json_text TEXT NOT NULL,
    markdown_text TEXT,
    status TEXT NOT NULL,
    PRIMARY KEY (batch_id, version)
);
CREATE TABLE IF NOT EXISTS agent_traces (
    trace_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    alarm_id TEXT NOT NULL,
    question TEXT NOT NULL,
    steps_json TEXT NOT NULL,
    refs_json TEXT NOT NULL,
    refused INTEGER NOT NULL,
    degraded INTEGER NOT NULL,
    fallback TEXT,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _alarm_id(candidate_id: str) -> str:
    return f"AL-{candidate_id}"


class BatchStore:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            self._migrate(conn)

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        """旧库只加列，不重写已有数据。"""
        candidate_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(candidates)")
        }
        if "evidence_meta_json" not in candidate_columns:
            conn.execute(
                "ALTER TABLE candidates ADD COLUMN evidence_meta_json "
                "TEXT NOT NULL DEFAULT '{}'"
            )
        if "support_meta_json" not in candidate_columns:
            conn.execute(
                "ALTER TABLE candidates ADD COLUMN support_meta_json "
                "TEXT NOT NULL DEFAULT '{}'"
            )
        review_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(reviews)")
        }
        if "report_version" not in review_columns:
            conn.execute(
                "ALTER TABLE reviews ADD COLUMN report_version "
                "INTEGER NOT NULL DEFAULT 0"
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def create_batch(
        self,
        batch_id: str,
        candidates: Sequence[CandidateRecord],
        *,
        anomalies: Sequence[Anomaly] = (),
        manifest_ref: str | None = None,
    ) -> None:
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO batches VALUES (?, ?, ?, ?)",
                    (
                        batch_id,
                        manifest_ref,
                        json.dumps([asdict(item) for item in anomalies], ensure_ascii=False),
                        _now(),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise BatchExists(batch_id) from exc
            try:
                conn.executemany(
                    "INSERT INTO candidates VALUES "
                    "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            batch_id,
                            item.id,
                            item.q_pair,
                            json.dumps(list(item.support)),
                            int(item.derived_fused),
                            item.n_independent,
                            item.vlm,
                            json.dumps(list(item.evidence_ids)),
                            json.dumps(item.evidence_meta, ensure_ascii=False),
                            json.dumps(item.support_meta, ensure_ascii=False),
                            item.box_area,
                            item.ts,
                        )
                        for item in candidates
                    ],
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"duplicate candidate id in batch {batch_id}") from exc

    def batch_exists(self, batch_id: str) -> bool:
        with self._connect() as conn:
            return (
                conn.execute(
                    "SELECT 1 FROM batches WHERE batch_id = ?", (batch_id,)
                ).fetchone()
                is not None
            )

    def grade(self, batch_id: str, budget: int = 20) -> GradeSummary:
        with self._connect() as conn:
            batch = self._batch_row(conn, batch_id)
            counts, cards, ranked, _ = self._recompute(
                conn,
                batch_id,
                budget=budget,
                version=1,
                anomalies=self._anomalies(batch),
                manifest_ref=batch["manifest_ref"],
            )
        return GradeSummary(
            counts=counts,
            queue=cards,
            over_budget=ranked.over_budget,
            suggestion=ranked.suggestion,
            report_version=1,
        )

    def report(self, batch_id: str, version: int | None = None) -> dict[str, Any]:
        with self._connect() as conn:
            self._batch_row(conn, batch_id)
            if version is None:
                row = conn.execute(
                    "SELECT json_text FROM reports WHERE batch_id = ? "
                    "ORDER BY version DESC LIMIT 1",
                    (batch_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT json_text FROM reports WHERE batch_id = ? AND version = ?",
                    (batch_id, version),
                ).fetchone()
            if row is None:
                raise ReportNotFound(f"{batch_id}: report v{version}")
            versions = [
                int(item["version"])
                for item in conn.execute(
                    "SELECT version FROM reports WHERE batch_id = ? ORDER BY version",
                    (batch_id,),
                ).fetchall()
            ]
        payload = json.loads(row["json_text"])
        payload["versions"] = versions
        return payload

    def report_markdown(self, batch_id: str, version: int | None = None) -> str:
        with self._connect() as conn:
            self._batch_row(conn, batch_id)
            if version is None:
                row = conn.execute(
                    "SELECT markdown_text FROM reports WHERE batch_id = ? "
                    "ORDER BY version DESC LIMIT 1",
                    (batch_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT markdown_text FROM reports "
                    "WHERE batch_id = ? AND version = ?",
                    (batch_id, version),
                ).fetchone()
        if row is None:
            raise ReportNotFound(f"{batch_id}: report v{version}")
        if row["markdown_text"] is None:
            raise MarkdownUnavailable(batch_id)
        return str(row["markdown_text"])

    def list_batches(self) -> tuple[BatchSummary, ...]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM batches ORDER BY created_at DESC, batch_id DESC"
            ).fetchall()
            summaries: list[BatchSummary] = []
            for row in rows:
                report = conn.execute(
                    "SELECT version, json_text FROM reports WHERE batch_id = ? "
                    "ORDER BY version DESC LIMIT 1",
                    (row["batch_id"],),
                ).fetchone()
                if report is None:
                    counts = dict.fromkeys(LEVELS, 0)
                    latest_version = None
                    graded = False
                else:
                    payload = json.loads(report["json_text"])
                    counts = {
                        level: int(payload["counts"].get(level, 0))
                        for level in LEVELS
                    }
                    latest_version = int(report["version"])
                    graded = True
                summaries.append(
                    BatchSummary(
                        batch_id=row["batch_id"],
                        created_at=row["created_at"],
                        counts=counts,
                        latest_version=latest_version,
                        graded=graded,
                    )
                )
        return tuple(summaries)

    def alarm_detail_by_id(self, alarm_id: str) -> AlarmDetail:
        with self._connect() as conn:
            alarm = conn.execute(
                "SELECT batch_id FROM alarms WHERE alarm_id = ?", (alarm_id,)
            ).fetchone()
        if alarm is None:
            raise AlarmNotFound(alarm_id)
        return self.alarm_detail(alarm["batch_id"], alarm_id)

    def alarm_detail(self, batch_id: str, alarm_id: str) -> AlarmDetail:
        with self._connect() as conn:
            self._batch_row(conn, batch_id)
            alarm = conn.execute(
                "SELECT * FROM alarms WHERE alarm_id = ? AND batch_id = ?",
                (alarm_id, batch_id),
            ).fetchone()
            if alarm is None:
                raise AlarmNotFound(alarm_id)
            candidate_row = conn.execute(
                "SELECT * FROM candidates WHERE batch_id = ? AND candidate_id = ?",
                (batch_id, alarm["candidate_id"]),
            ).fetchone()
            if candidate_row is None:  # pragma: no cover - 外键由写入路径保证
                raise AlarmNotFound(alarm_id)
            record = self._to_candidate(candidate_row)
            reviews = tuple(
                self._to_review(row)
                for row in conn.execute(
                    "SELECT * FROM reviews WHERE alarm_id = ? ORDER BY review_id",
                    (alarm_id,),
                ).fetchall()
            )

        result = regrade(record.grade_candidate(), reviews, alarm_id=alarm_id)
        return AlarmDetail(
            alarm={
                "id": alarm_id,
                "batch_id": batch_id,
                "level": alarm["level"],
                "rank": alarm["rank"],
                "reason_codes": list(result.reason_codes) if result else [],
                "candidate_ids": [record.id],
            },
            candidates=(
                {
                    "candidate_id": record.id,
                    "n_independent": record.n_independent,
                    "q_pair": record.q_pair,
                    "derived": {"fused": record.derived_fused},
                    "vlm": {"status": record.vlm},
                    "support": {
                        source: record.support_meta.get(source)
                        for source in ("vi", "ir")
                    },
                    "evidence": {
                        kind: record.evidence_meta.get(kind)
                        for kind in ("vi", "ir", "crop")
                    },
                },
            ),
        )

    def reviews_for_batch(self, batch_id: str) -> tuple[Review, ...]:
        with self._connect() as conn:
            self._batch_row(conn, batch_id)
            rows = conn.execute(
                "SELECT r.* FROM reviews r JOIN alarms a ON r.alarm_id = a.alarm_id "
                "WHERE a.batch_id = ? ORDER BY r.review_id",
                (batch_id,),
            ).fetchall()
        return tuple(self._to_review(row) for row in rows)

    def reviews_for_alarm(self, alarm_id: str) -> tuple[Review, ...]:
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM alarms WHERE alarm_id = ?", (alarm_id,)
            ).fetchone() is None:
                raise AlarmNotFound(alarm_id)
            rows = conn.execute(
                "SELECT * FROM reviews WHERE alarm_id = ? ORDER BY review_id",
                (alarm_id,),
            ).fetchall()
        return tuple(self._to_review(row) for row in rows)

    def review(
        self,
        alarm_id: str,
        verdict: str,
        *,
        note: str = "",
        reviewer: str = "",
        created_at: str | None = None,
    ) -> ReviewOutcome:
        if verdict not in VERDICTS:
            raise InvalidVerdictError(
                f"invalid verdict {verdict!r}, expected one of {VERDICTS}"
            )
        with self._connect() as conn:
            alarm = conn.execute(
                "SELECT * FROM alarms WHERE alarm_id = ?", (alarm_id,)
            ).fetchone()
            if alarm is None:
                raise AlarmNotFound(alarm_id)
            batch_id = alarm["batch_id"]
            batch = self._batch_row(conn, batch_id)
            version = self._next_version(conn, batch_id)
            conn.execute(
                "INSERT INTO reviews "
                "(alarm_id, verdict, note, reviewer, created_at, report_version) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (alarm_id, verdict, note, reviewer, created_at or _now(), version),
            )
            _, _, _, results = self._recompute(
                conn,
                batch_id,
                budget=20,
                version=version,
                anomalies=self._anomalies(batch),
                manifest_ref=batch["manifest_ref"],
            )

        level_after = next(
            result.level
            for result in results
            if result.candidate_id == alarm["candidate_id"]
        )
        return ReviewOutcome(report_version=version, level_after=level_after)

    def add_agent_trace(
        self,
        *,
        trace_id: str,
        batch_id: str,
        alarm_id: str,
        question: str,
        steps: Sequence[dict[str, Any]],
        refs: Sequence[dict[str, Any]],
        refused: bool,
        degraded: bool,
        fallback: str | None,
        created_at: str | None = None,
    ) -> AgentTrace:
        stamp = created_at or _now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO agent_traces (trace_id, batch_id, alarm_id, question, "
                "steps_json, refs_json, refused, degraded, fallback, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    trace_id,
                    batch_id,
                    alarm_id,
                    question[:200],
                    json.dumps(list(steps), ensure_ascii=False),
                    json.dumps(list(refs), ensure_ascii=False),
                    int(refused),
                    int(degraded),
                    fallback,
                    stamp,
                ),
            )
        return AgentTrace(
            trace_id=trace_id,
            batch_id=batch_id,
            alarm_id=alarm_id,
            question=question[:200],
            steps=tuple(steps),
            refs=tuple(refs),
            refused=refused,
            degraded=degraded,
            fallback=fallback,
            created_at=stamp,
        )

    def agent_traces(
        self, batch_id: str, alarm_id: str, *, limit: int = 20
    ) -> tuple[AgentTrace, ...]:
        with self._connect() as conn:
            self._batch_row(conn, batch_id)
            rows = conn.execute(
                "SELECT * FROM agent_traces WHERE batch_id = ? AND alarm_id = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (batch_id, alarm_id, max(1, min(int(limit), 100))),
            ).fetchall()
        return tuple(
            AgentTrace(
                trace_id=row["trace_id"],
                batch_id=row["batch_id"],
                alarm_id=row["alarm_id"],
                question=row["question"],
                steps=tuple(json.loads(row["steps_json"])),
                refs=tuple(json.loads(row["refs_json"])),
                refused=bool(row["refused"]),
                degraded=bool(row["degraded"]),
                fallback=row["fallback"],
                created_at=row["created_at"],
            )
            for row in rows
        )

    def _batch_row(self, conn: sqlite3.Connection, batch_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM batches WHERE batch_id = ?", (batch_id,)
        ).fetchone()
        if row is None:
            raise BatchNotFound(batch_id)
        return row

    @staticmethod
    def _anomalies(batch: sqlite3.Row) -> tuple[Anomaly, ...]:
        return tuple(
            Anomaly(
                clip_id=item.get("clip_id"),
                reasons=tuple(item.get("reasons", ())),
                paths=tuple(item.get("paths", ())),
            )
            for item in json.loads(batch["anomalies_json"])
        )

    @staticmethod
    def _next_version(conn: sqlite3.Connection, batch_id: str) -> int:
        row = conn.execute(
            "SELECT MAX(version) AS version FROM reports WHERE batch_id = ?",
            (batch_id,),
        ).fetchone()
        return int(row["version"] or 0) + 1

    @staticmethod
    def _to_review(row: sqlite3.Row) -> Review:
        return Review(
            id=str(row["review_id"]),
            alarm_id=row["alarm_id"],
            verdict=row["verdict"],
            note=row["note"],
            reviewer=row["reviewer"],
            created_at=row["created_at"],
            report_version=row["report_version"],
        )

    @staticmethod
    def _to_candidate(row: sqlite3.Row) -> CandidateRecord:
        return CandidateRecord(
            id=row["candidate_id"],
            support=tuple(json.loads(row["support_json"])),
            q_pair=row["q_pair"],
            derived_fused=bool(row["derived_fused"]),
            n_independent=row["n_independent"],
            vlm=row["vlm"],
            evidence_ids=tuple(json.loads(row["evidence_json"])),
            box_area=row["box_area"],
            ts=row["ts"],
            evidence_meta=dict(json.loads(row["evidence_meta_json"])),
            support_meta=dict(json.loads(row["support_meta_json"])),
        )

    def _recompute(
        self,
        conn: sqlite3.Connection,
        batch_id: str,
        *,
        budget: int,
        version: int,
        anomalies: tuple[Anomaly, ...],
        manifest_ref: str | None,
    ) -> tuple[
        dict[str, int],
        tuple[AlarmCard, ...],
        Any,
        tuple[GradeResult, ...],
    ]:
        candidate_rows = conn.execute(
            "SELECT * FROM candidates WHERE batch_id = ? ORDER BY candidate_id",
            (batch_id,),
        ).fetchall()
        reviews = [
            self._to_review(row)
            for row in conn.execute(
                "SELECT r.* FROM reviews r JOIN alarms a ON r.alarm_id = a.alarm_id "
                "WHERE a.batch_id = ? ORDER BY r.review_id",
                (batch_id,),
            ).fetchall()
        ]
        by_alarm: dict[str, list[Review]] = defaultdict(list)
        for review in reviews:
            by_alarm[review.alarm_id].append(review)

        records = [self._to_candidate(row) for row in candidate_rows]
        results: list[GradeResult] = []
        for record in records:
            key = _alarm_id(record.id)
            result = regrade(record.grade_candidate(), by_alarm.get(key, ()), alarm_id=key)
            if result is not None:
                results.append(result)

        by_id = {record.id: record for record in records}
        ranked = rank(
            [
                RankItem(
                    id=result.candidate_id,
                    level=result.level,
                    support=frozenset(by_id[result.candidate_id].support),
                    box_area=by_id[result.candidate_id].box_area,
                    ts=by_id[result.candidate_id].ts,
                )
                for result in results
            ],
            budget,
        )
        queue_rank = {
            item.id: index for index, item in enumerate(ranked.queue, start=1)
        }
        result_by_id = {result.candidate_id: result for result in results}
        cards = tuple(
            AlarmCard(
                id=_alarm_id(item.id),
                level=item.level,
                candidate_ids=(item.id,),
                evidence_ids=result_by_id[item.id].evidence_ids,
                reason_codes=result_by_id[item.id].reason_codes,
                rank=index,
            )
            for index, item in enumerate(ranked.queue, start=1)
        )

        conn.execute("DELETE FROM alarms WHERE batch_id = ?", (batch_id,))
        conn.executemany(
            "INSERT INTO alarms (alarm_id, batch_id, candidate_id, level, rank) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (
                    _alarm_id(result.candidate_id),
                    batch_id,
                    result.candidate_id,
                    result.level,
                    queue_rank.get(result.candidate_id, 0),
                )
                for result in results
            ],
        )

        counts = dict.fromkeys(LEVELS, 0)
        for result in results:
            counts[result.level] += 1
        data = ReportData(
            batch_id=batch_id,
            version=version,
            alarms=cards,
            anomalies=anomalies,
            manifest_ref=manifest_ref,
            normal_count=counts["normal"],
            counts_override=counts,
            review_budget=budget,
            deferred_count=len(ranked.deferred),
            over_budget=ranked.over_budget,
            suggestion=ranked.suggestion,
        )
        bundle = render_report(data)
        conn.execute(
            "INSERT INTO reports (batch_id, version, json_text, markdown_text, status) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(batch_id, version) DO UPDATE SET "
            "json_text = excluded.json_text, markdown_text = excluded.markdown_text, "
            "status = excluded.status",
            (batch_id, version, bundle.json_text, bundle.markdown_text, bundle.status),
        )
        return counts, cards, ranked, tuple(results)
