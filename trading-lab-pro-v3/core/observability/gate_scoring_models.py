"""
Phase 2 gate tuning: overblocking decomposition, proposal_confidence, expected labels.
Spec: docs/v9/gate_tuning_phase_2_scoring.md §5, §9.
"""
from __future__ import annotations

from typing import Any


def stale_pressure_scalar(impact: dict[str, Any]) -> float:
    return 1.0 if impact.get("stale_candidate_warning_4h_active") else 0.0


def compute_score_components(
    *,
    block_share: float,
    stale_pressure: float,
    missed_opportunity: float,
    protective_value: float,
) -> dict[str, float]:
    return {
        "block_share": max(0.0, min(1.0, float(block_share))),
        "stale_candidate_pressure": max(0.0, min(1.0, float(stale_pressure))),
        "missed_opportunity_score": max(0.0, min(1.0, float(missed_opportunity))),
        "protective_value": max(0.0, min(1.0, float(protective_value))),
    }


def compute_overblocking_phase2(components: dict[str, float], policy: dict[str, Any]) -> float:
    w = policy.get("weights") or {}
    w1 = float(w.get("w_block_share", 0.35) or 0.0)
    w2 = float(w.get("w_stale_pressure", w.get("w_stale_candidate_pressure", 0.2)) or 0.0)
    w3 = float(w.get("w_missed_opportunity", 0.0) or 0.0)
    w4 = float(w.get("w_protective_value", 0.0) or 0.0)
    b = float(components.get("block_share") or 0.0)
    s = float(components.get("stale_candidate_pressure") or 0.0)
    m = float(components.get("missed_opportunity_score") or 0.0)
    p = float(components.get("protective_value") or 0.0)
    raw = w1 * b + w2 * s + w3 * m - w4 * p
    return round(raw, 4)


def proposal_confidence(
    *,
    sample_size: int,
    followup_coverage: float,
    missed: float,
    protective: float,
    score_24h: float | None,
    score_7d: float | None,
) -> str:
    cov = float(followup_coverage or 0.0)
    n = int(sample_size or 0)
    conflict = False
    if (
        score_24h is not None
        and score_7d is not None
        and n >= 10
        and abs(float(score_24h) - float(score_7d)) > 0.28
    ):
        conflict = True
    spread = abs(float(missed) - float(protective))
    if n >= 25 and cov >= 0.7 and spread >= 0.15 and not conflict:
        return "high"
    if n >= 10 and cov >= 0.4:
        return "medium"
    return "low"


def expected_throughput_gain(
    *,
    overblocking: float,
    block_share: float,
    missed: float,
) -> str:
    if overblocking >= 0.45 and (block_share >= 0.15 or missed >= 0.35):
        return "high"
    if overblocking >= 0.22:
        return "medium"
    return "low"


def expected_quality_risk(
    *,
    protective: float,
    missed: float,
    followup_coverage: float,
) -> str:
    if followup_coverage < 0.15:
        return "unknown"
    if protective >= 0.35 and protective > missed + 0.12:
        return "high"
    if protective >= 0.2:
        return "medium"
    if missed >= 0.25 and missed > protective + 0.1:
        return "low-medium"
    return "low"


def quality_risk_if_relaxed(
    *,
    protective: float,
    missed: float,
    coverage: float,
) -> str:
    if coverage < 0.12:
        return "unknown"
    if protective >= 0.3 and protective >= missed:
        return "high"
    if protective >= 0.15 or missed >= 0.35:
        return "medium"
    return "low"


def build_why_now(components: dict[str, float], *, coverage: float | None = None) -> str:
    parts = [
        f"block={components.get('block_share', 0):.2f}",
        f"stale={components.get('stale_candidate_pressure', 0):.2f}",
        f"missed={components.get('missed_opportunity_score', 0):.2f}",
        f"protective={components.get('protective_value', 0):.2f}",
    ]
    if coverage is not None:
        parts.append(f"coverage={float(coverage):.2f}")
    return ", ".join(parts)


def reason_summary_from_components(components: dict[str, float], *, coverage: float) -> str:
    m = float(components.get("missed_opportunity_score") or 0)
    p = float(components.get("protective_value") or 0)
    b = float(components.get("block_share") or 0)
    st = float(components.get("stale_candidate_pressure") or 0)
    if coverage < 0.12:
        return f"Block share {b:.2f}; sparse shadow follow-up (coverage {coverage:.2f}) — missed/protective weakly observed."
    if m > p + 0.08:
        return f"Blocked often (share {b:.2f}), stale={st:.2f}; follow-up leans missed-good vs protected — consider gentle relax."
    if p > m + 0.08:
        return f"Blocked often (share {b:.2f}); follow-up leans protective — keep or tighten before relaxing."
    return f"Mixed follow-up (missed {m:.2f} vs prot {p:.2f}); review thresholds manually."
