"""
System v10 Phase 3 — opportunity ranking cho market view (observability).
Không đọc cycle / không đổi routing; chỉ ghi vào scan snapshot khi phase3_opportunity_ranking.enabled.
"""
from __future__ import annotations

from typing import Any

from core.system_v10.config import is_system_v10_enabled, load_system_v10_config
from core.system_v10.scan_snapshot import market_scored_rows_for_v10
from core.universe.strategy_fit import STRATEGIES


def is_phase3_opportunity_ranking_enabled() -> bool:
    if not is_system_v10_enabled():
        return False
    p3 = load_system_v10_config().get("phase3_opportunity_ranking") or {}
    return bool(p3.get("enabled", False))


def _penalty_tier_advisory_score() -> tuple[float, list[str]]:
    tags: list[str] = []
    try:
        from core.observability.anti_freeze_metrics import load_anti_freeze_config
        from core.observability.penalty_engine import load_penalty_engine_config

        root = load_anti_freeze_config()
        pe = load_penalty_engine_config(root)
        gates = pe.get("gates") if isinstance(pe.get("gates"), dict) else {}
        if pe.get("enabled") and gates:
            return 0.88, ["PENALTY_TIER_ADVISORY_NEUTRAL", "penalty_engine_enabled_no_symbol_state"]
        return 1.0, ["PENALTY_ENGINE_OFF_OR_EMPTY"]
    except Exception:
        return 0.85, ["PENALTY_TIER_ADVISORY_FALLBACK"]


def _normalize_weights(w: dict[str, Any]) -> dict[str, float]:
    keys = (
        "strategy_score",
        "tradability_score",
        "execution_readiness_score",
        "penalty_tier_score",
        "portfolio_fit_score",
    )
    raw = {k: float(w.get(k, 0) or 0) for k in keys}
    s = sum(raw.values())
    if s <= 0:
        return {k: 1.0 / len(keys) for k in keys}
    return {k: raw[k] / s for k in keys}


def _one_opportunity(
    *,
    symbol: str,
    strategy: str,
    row: dict[str, Any],
    thresholds: dict[str, float],
    exec_set: set[str],
    weights: dict[str, float],
    portfolio_fit_default: float,
    penalty_s: float,
    penalty_tags: list[str],
) -> dict[str, Any]:
    scores = row.get("scores") if isinstance(row.get("scores"), dict) else {}
    pass_th = row.get("pass_threshold") if isinstance(row.get("pass_threshold"), dict) else {}
    raw_s = float(scores.get(strategy, 0) or 0)
    th = float(thresholds.get(strategy, 0.5) or 0.5)
    passed = bool(pass_th.get(strategy))
    strategy_score = round(max(0.0, min(1.0, raw_s)), 4)

    if passed and th < 1.0:
        margin = max(0.0, raw_s - th) / max(1e-9, 1.0 - th)
    else:
        margin = 0.0
    tradability_score = round(0.45 + 0.55 * min(1.0, margin * 1.15) * (1.0 if passed else 0.25), 4)

    sym_u = (symbol or "").strip().upper()
    in_exec = sym_u in exec_set
    execution_readiness_score = 1.0 if in_exec else 0.38
    portfolio_fit_score = round(float(portfolio_fit_default), 4)

    reason_tags: list[str] = [
        "SETUP_VALIDITY_PASS" if passed else "SETUP_VALIDITY_WEAK",
        "MARKET_VIEW_PHASE2_ROW",
    ]
    if in_exec:
        reason_tags.append("EXECUTION_SCOPE_SYMBOL_MATCH")
    else:
        reason_tags.append("EXECUTION_SCOPE_SYMBOL_MISS")
    reason_tags.extend(penalty_tags[:2])

    fin = (
        weights["strategy_score"] * strategy_score
        + weights["tradability_score"] * tradability_score
        + weights["execution_readiness_score"] * execution_readiness_score
        + weights["penalty_tier_score"] * penalty_s
        + weights["portfolio_fit_score"] * portfolio_fit_score
    )
    final_opportunity_score = round(float(fin), 4)

    strength_axes: list[str] = []
    weakness_axes: list[str] = []
    if strategy_score >= 0.65:
        strength_axes.append("strategy_score")
    elif strategy_score < 0.5:
        weakness_axes.append("strategy_score")
    if tradability_score >= 0.75:
        strength_axes.append("tradability_score")
    else:
        weakness_axes.append("tradability_score")
    if not in_exec:
        weakness_axes.append("execution_readiness_score")

    return {
        "symbol": sym_u,
        "strategy": strategy,
        "strategy_score": strategy_score,
        "tradability_score": tradability_score,
        "execution_readiness_score": round(execution_readiness_score, 4),
        "penalty_tier_score": round(penalty_s, 4),
        "portfolio_fit_score": portfolio_fit_score,
        "final_opportunity_score": final_opportunity_score,
        "reason_tags": reason_tags,
        "v10_attribution_hints": {
            "primary_gate_groups": (
                ["setup_validity", "execution_safety"]
                if passed
                else ["setup_validity"]
            ),
            "strength_axes": strength_axes,
            "weakness_axes": weakness_axes,
        },
    }


def build_phase3_ranked_opportunities_bundle(
    *,
    cfg_universe: dict[str, Any],
    single_mode: str | None,
    scored_rows: list[dict[str, Any]],
    scored_rows_all_strategies: list[dict[str, Any]],
    thresholds: dict[str, float],
    execution_symbols: list[str],
) -> dict[str, Any]:
    """
    Trả dict { ranked_opportunities: {...} } hoặc {} nếu tắt / không có rows.
    """
    if not is_phase3_opportunity_ranking_enabled():
        return {}

    rows_m = market_scored_rows_for_v10(
        single_mode=single_mode,
        scored_rows=scored_rows,
        scored_rows_all_strategies=scored_rows_all_strategies,
    )
    if not rows_m:
        return {}

    v10 = load_system_v10_config()
    p3 = v10.get("phase3_opportunity_ranking") or {}
    weights = _normalize_weights(p3.get("weights") or {})
    top_all = max(1, int(p3.get("top_n_all_strategy", 30) or 30))
    top_ex = max(1, int(p3.get("top_n_execution_scope", 20) or 20))
    missed_min = float(p3.get("missed_min_final_score", 0.45) or 0.45)
    top_missed = max(1, int(p3.get("top_n_missed", 15) or 15))
    pf_def = float(p3.get("advisory_portfolio_fit_default", 0.75) or 0.75)

    exec_set = {str(s).strip().upper() for s in execution_symbols if str(s).strip()}
    pen_s, pen_tags = _penalty_tier_advisory_score()

    cands: list[dict[str, Any]] = []
    for row in rows_m:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").strip().upper()
        if not sym:
            continue
        for strat in STRATEGIES:
            pt = row.get("pass_threshold") if isinstance(row.get("pass_threshold"), dict) else {}
            if not bool(pt.get(strat)):
                continue
            cands.append(
                _one_opportunity(
                    symbol=sym,
                    strategy=strat,
                    row=row,
                    thresholds=thresholds,
                    exec_set=exec_set,
                    weights=weights,
                    portfolio_fit_default=pf_def,
                    penalty_s=pen_s,
                    penalty_tags=pen_tags,
                )
            )

    cands.sort(
        key=lambda x: (
            -float(x["final_opportunity_score"]),
            -float(x["strategy_score"]),
            x["symbol"],
            x["strategy"],
        )
    )

    all_top = cands[:top_all]
    ex_top = sorted(
        [c for c in cands if c["symbol"] in exec_set],
        key=lambda x: (
            -float(x["final_opportunity_score"]),
            -float(x["strategy_score"]),
            x["symbol"],
            x["strategy"],
        ),
    )[:top_ex]

    missed: list[dict[str, Any]] = []
    for c in cands:
        if c["symbol"] in exec_set:
            continue
        if float(c["final_opportunity_score"]) < missed_min:
            continue
        missed.append(c)
    missed.sort(
        key=lambda x: (-float(x["final_opportunity_score"]), -float(x["strategy_score"]), x["symbol"], x["strategy"])
    )
    missed = missed[:top_missed]

    apply_ex = bool((v10.get("execution") or {}).get("apply_opportunity_ranking"))
    return {
        "ranked_opportunities": {
            "schema_phase": 3,
            "comment": (
                "Intervention: execution.apply_opportunity_ranking=true — universe refresh có thể thu hẹp execution_symbols theo execution_scope_top."
                if apply_ex
                else "Observe: execution.apply_opportunity_ranking=false — ranking chỉ trên snapshot / advisory; không đổi execution_symbols."
            ),
            "apply_opportunity_ranking": apply_ex,
            "weights_effective": weights,
            "strategies_evaluated": list(STRATEGIES),
            "all_strategy_top": all_top,
            "execution_scope_top": ex_top,
            "missed_due_to_execution_scope": missed,
        }
    }


def maybe_apply_ranking_to_execution_symbols(
    execution_symbols: list[str],
    phase3_bundle: dict[str, Any],
) -> tuple[list[str], dict[str, Any]]:
    """
    Khi execution.apply_opportunity_ranking=true và có execution_scope_top, thu hẹp danh sách
    symbol thực thi theo thứ hạng Phase 3 (tối đa top_n_execution_scope).
    Fallback: giữ nguyên nếu cờ tắt, bundle rỗng, hoặc ranking không sinh symbol hợp lệ.
    """
    meta: dict[str, Any] = {"applied": False}
    if not execution_symbols or not phase3_bundle:
        meta["reason"] = "no_input"
        return list(execution_symbols), meta
    v10 = load_system_v10_config()
    if not bool((v10.get("execution") or {}).get("apply_opportunity_ranking")):
        meta["reason"] = "apply_opportunity_ranking_false"
        return list(execution_symbols), meta
    ro = phase3_bundle.get("ranked_opportunities") or {}
    ex_top = ro.get("execution_scope_top") or []
    if not ex_top:
        meta["reason"] = "no_execution_scope_top"
        return list(execution_symbols), meta
    p3 = v10.get("phase3_opportunity_ranking") or {}
    top_n = max(1, int(p3.get("top_n_execution_scope") or 20))
    exec_set = {str(s).strip().upper() for s in execution_symbols if str(s).strip()}
    seen: set[str] = set()
    out: list[str] = []
    for c in ex_top:
        if not isinstance(c, dict):
            continue
        sym = str(c.get("symbol") or "").strip().upper()
        if not sym or sym in seen or sym not in exec_set:
            continue
        seen.add(sym)
        out.append(sym)
    if not out:
        meta["reason"] = "ranking_ordered_empty_fallback"
        return list(execution_symbols), meta
    trimmed = out[:top_n]
    meta["applied"] = True
    meta["before_n"] = len(execution_symbols)
    meta["after_n"] = len(trimmed)
    meta["top_n_cap"] = top_n
    return trimmed, meta
