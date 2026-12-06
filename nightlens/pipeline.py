"""切片间胶水：002 候选 → 003 定级输入，定级结论 → 告警卡。"""

from __future__ import annotations

from collections.abc import Sequence

from nightlens.associate import Candidate
from nightlens.grade import GradeCandidate, GradeResult
from nightlens.report import AlarmCard


def to_grade_candidate(
    candidate: Candidate,
    *,
    q_pair: str,
    vlm: str = "not_run",
    evidence_ids: Sequence[str] = (),
) -> GradeCandidate:
    """只把 VI/IR 独立源放进 support；fused 仅映射到 derived_fused。"""
    return GradeCandidate(
        id=candidate.id,
        q_pair=q_pair,
        support=frozenset(candidate.support),
        derived_fused=bool(candidate.derived.get("fused", False)),
        n_independent=candidate.n_independent,
        vlm=vlm,
        evidence_ids=tuple(dict.fromkeys(evidence_ids)),
    )


def to_alarm(result: GradeResult, *, rank: int) -> AlarmCard:
    return AlarmCard(
        id=f"AL-{result.candidate_id}",
        level=result.level,
        candidate_ids=(result.candidate_id,),
        evidence_ids=result.evidence_ids,
        reason_codes=result.reason_codes,
        rank=rank,
    )
