"""批次状态存储（SQLite）：候选、告警、复核与版本化简报。

只做单进程 worker 的内置持久化（D-005）；不做任务队列。
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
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

    def grade_candidate(self) -> GradeCandidate:
        return GradeCandidate(
            id=self.id,
            q_pair=self.q_pair,
            support=frozenset(self.support),
            derived_fused=self.derived_fused,
            n_independent=self.n_independent,
            vlm=self.vlm,
            evidence_ids=self.evidence_ids,
        )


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
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    batch_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    json_text TEXT NOT NULL,
    markdown_text TEXT,
    status TEXT NOT NULL,
    PRIMARY KEY (batch_id, version)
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
                    "INSERT INTO candidates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                            item.box_area,
                            item.ts,
                        )
                        for item in candidates
                    ],
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"duplicate candidate id in batch {batch_id}") from exc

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
        return json.loads(row["json_text"])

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
            conn.execute(
                "INSERT INTO reviews (alarm_id, verdict, note, reviewer, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (alarm_id, verdict, note, reviewer, created_at or _now()),
            )
            version = self._next_version(conn, batch_id)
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
