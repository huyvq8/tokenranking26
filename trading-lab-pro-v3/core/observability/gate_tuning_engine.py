"""
Gate tuning engine: Phase 2 scoring (block + stale + missed − protective), proposals, store.
Spec: docs/v9/auto_gate_tuning_and_essential_dashboard.md; docs/v9/gate_tuning_phase_2_scoring.md.
"""
from __future__ import annotations

import uuid
from typing import Any

from core.observability.gate_followup_outcomes import compute_followup_by_gate
from core.observability.gate_impact_analyzer import analyze_gate_impact
from core.observability.gate_penalty_coverage import iter_decision_rows
from core.observability.gate_scoring_models import (
    build_why_now,
    compute_overblocking_phase2,
    compute_score_components,
    expected_quality_risk,
    expected_throughput_gain,
    proposal_confidence,
    quality_risk_if_relaxed,
    reason_summary_from_components,
    stale_pressure_scalar,
)
from core.observability.gate_tuning_policy import load_gate_tuning_policy
from core.observability.gate_tuning_registry import gate_tuning_meta
from core.observability.gate_tuning_store import append_proposals, load_store
from core.observability.penalty_engine import load_penalty_engine_config
from core.observability.anti_freeze_metrics import load_anti_freeze_config


def compute_overblocking_score(
    *,
    block_share: float,
    stale_pressure: float,
    policy: dict[str, Any],
    missed_opportunity: float = 0.0,
    protective_value: float = 0.0,
) -> float:
    """Backward-compatible name; uses Phase 2 weights when w_missed / w_protective set in policy."""
    comp = compute_score_components(
        block_share=block_share,
        stale_pressure=stale_pressure,
        missed_opportunity=missed_opportunity,
        protective_value=protective_value,
    )
    return compute_overblocking_phase2(comp, policy)


def _followup_gate(fu: dict[str, Any] | None, code: str) -> dict[str, Any]:
    if not fu or not isinstance(fu.get("gates"), dict):
        return {}
    g = fu["gates"].get(code)
    return g if isinstance(g, dict) else {}


def _single_gate_scores(
    gate_code: str,
    *,
    impact: dict[str, Any],
    followup: dict[str, Any] | None,
    policy: dict[str, Any],
) -> dict[str, Any] | None:
    gr = next((g for g in (impact.get("gates") or []) if g.get("gate_code") == gate_code), None)
    if not gr:
        return None
    share = float(gr.get("block_share") or 0.0)
    stale_p = stale_pressure_scalar(impact)
    fu = _followup_gate(followup, gate_code)
    missed = float(fu.get("missed_opportunity_score") or 0.0)
    prot = float(fu.get("protective_value") or 0.0)
    comp = compute_score_components(
        block_share=share,
        stale_pressure=stale_p,
        missed_opportunity=missed,
        protective_value=prot,
    )
    ob = compute_overblocking_phase2(comp, policy)
    return {
        "gate_code": gate_code,
        "block_share": share,
        "count": gr.get("count_24h_or_window"),
        "score_components": comp,
        "overblocking_score": ob,
        "sample_size": int(fu.get("sample_size") or 0),
        "followup_coverage": float(fu.get("followup_coverage") or 0.0),
        "missed_opportunity_score": missed,
        "protective_value": prot,
    }


def build_ranking(
    impact: dict[str, Any],
    policy: dict[str, Any],
    *,
    followup_24: dict[str, Any] | None = None,
    impact_7d: dict[str, Any] | None = None,
    followup_7d: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for g in impact.get("gates") or []:
        code = str(g.get("gate_code") or "")
        s24 = _single_gate_scores(code, impact=impact, followup=followup_24, policy=policy)
        if not s24:
            continue
        s7 = (
            _single_gate_scores(code, impact=impact_7d or impact, followup=followup_7d, policy=policy)
            if impact_7d is not None
            else None
        )
        cov = s24["followup_coverage"]
        n = s24["sample_size"]
        conf = proposal_confidence(
            sample_size=n,
            followup_coverage=cov,
            missed=s24["missed_opportunity_score"],
            protective=s24["protective_value"],
            score_24h=s24["overblocking_score"],
            score_7d=s7["overblocking_score"] if s7 else None,
        )
        share = s24["block_share"]
        meta = gate_tuning_meta(code)
        out.append(
            {
                **s24,
                "overblocking_score_7d": s7["overblocking_score"] if s7 else None,
                "proposal_confidence": conf,
                "freeze_impact": "high" if share >= 0.2 else ("medium" if share >= 0.08 else "low"),
                "quality_risk_if_relaxed": quality_risk_if_relaxed(
                    protective=s24["protective_value"],
                    missed=s24["missed_opportunity_score"],
                    coverage=cov,
                ),
                "why_now": build_why_now(s24["score_components"], coverage=cov),
                "kind": meta.get("kind"),
            }
        )
    out.sort(key=lambda x: -float(x.get("overblocking_score") or 0))
    return out


def compute_ranking_bundle(
    *,
    log_path: Any = None,
    hours_primary: float = 24.0,
    hours_compare: float = 168.0,
) -> dict[str, Any]:
    policy = load_gate_tuning_policy()
    rows = iter_decision_rows(log_path)
    hp = max(1.0, float(hours_primary))
    hc = max(hp, float(hours_compare))
    imp24 = analyze_gate_impact(hours=hp, rows=rows, tunable_cfg=policy)
    imp7 = analyze_gate_impact(hours=hc, rows=rows, tunable_cfg=policy)
    fu24 = compute_followup_by_gate(rows, hours=hp, tunable_cfg=policy)
    fu7 = compute_followup_by_gate(rows, hours=hc, tunable_cfg=policy)
    ranking = build_ranking(
        imp24,
        policy,
        followup_24=fu24,
        impact_7d=imp7,
        followup_7d=fu7,
    )
    return {
        "policy": policy,
        "impact_24": imp24,
        "impact_7d": imp7,
        "followup_24": fu24,
        "followup_7d": fu7,
        "ranking": ranking,
    }


def propose_for_gate(
    gate: dict[str, Any],
    *,
    af: dict[str, Any],
    mode: str,
    window_hours: float = 24.0,
) -> dict[str, Any] | None:
    code = str(gate.get("gate_code") or "")
    pe = load_penalty_engine_config(af)
    gates_cfg = pe.get("gates") if isinstance(pe.get("gates"), dict) else {}
    row = gates_cfg.get(code) if isinstance(gates_cfg.get(code), dict) else {}
    cur_mode = str(row.get("mode", "hard") or "hard")
    cur_pen = row.get("penalty")
    comp = gate.get("score_components") or {}
    cov = float(gate.get("followup_coverage") or 0.0)
    reason = reason_summary_from_components(comp, coverage=cov)
    proposal_txt = (
        f"Review gate {code}: {gate.get('why_now', '')}. "
        f"Current penalty_engine mode={cur_mode} penalty={cur_pen}. "
        f"If overblocking: soft + penalty or reduce |penalty| by 0.02 (manual / future TTL)."
    )
    etg = expected_throughput_gain(
        overblocking=float(gate.get("overblocking_score") or 0),
        block_share=float(comp.get("block_share") or 0),
        missed=float(comp.get("missed_opportunity_score") or 0),
    )
    eqr = expected_quality_risk(
        protective=float(comp.get("protective_value") or 0),
        missed=float(comp.get("missed_opportunity_score") or 0),
        followup_coverage=cov,
    )
    return {
        "proposal_id": uuid.uuid4().hex[:16],
        "window_hours": int(max(1.0, float(window_hours))),
        "gate_code": code,
        "proposal_type": "recommend_penalty_or_threshold",
        "proposal": proposal_txt,
        "reason_summary": reason,
        "why_now": gate.get("why_now"),
        "current_mode": cur_mode,
        "current_penalty": cur_pen,
        "current_threshold": None,
        "proposed_value": None,
        "score_components": comp,
        "overblocking_score": gate.get("overblocking_score"),
        "proposal_confidence": gate.get("proposal_confidence"),
        "expected_throughput_gain": etg,
        "expected_quality_risk": eqr,
        "followup_coverage": round(cov, 4),
        "sample_size": int(gate.get("sample_size") or 0),
        "status": "proposed",
        "automation_mode": mode,
        "confidence": gate.get("proposal_confidence"),
    }


def run_gate_tuning_cycle(
    *,
    hours: float = 24.0,
    persist_proposals: bool = True,
    log_path: Any = None,
) -> dict[str, Any]:
    policy = load_gate_tuning_policy()
    mode = str(policy.get("automation_mode") or "recommend_only")
    af = load_anti_freeze_config()
    bundle = compute_ranking_bundle(log_path=log_path, hours_primary=hours, hours_compare=168.0)
    ranking = bundle["ranking"]
    min_s = float(policy.get("min_overblocking_score_for_proposal", 0.12) or 0.12)
    max_n = int(policy.get("max_proposals_per_run", 5) or 5)

    proposals: list[dict[str, Any]] = []
    for g in ranking:
        if float(g.get("overblocking_score") or 0) < min_s:
            continue
        p = propose_for_gate(g, af=af, mode=mode, window_hours=hours)
        if p:
            proposals.append(p)
        if len(proposals) >= max_n:
            break

    if persist_proposals and proposals:
        append_proposals(proposals)

    return {
        "automation_mode": mode,
        "impact": bundle["impact_24"],
        "impact_7d": bundle["impact_7d"],
        "followup_24": bundle["followup_24"],
        "followup_7d": bundle["followup_7d"],
        "ranking_top": ranking[:15],
        "proposals_this_run": proposals,
        "policy": {"min_score": min_s, "max_proposals": max_n},
        "why_now_run": (
            "Top gates ranked by Phase 2 score (block + stale + missed − protective); "
            "shadow_outcome raises follow-up coverage when shadow follow-up is enabled."
        ),
    }


def recent_proposals_from_store(*, limit: int = 15) -> list[dict[str, Any]]:
    st = load_store()
    props = list(st.get("proposals") or [])
    return props[-limit:]
