"""Structured root-cause for post-sizing rejects (internal floor, policy chain, exchange lot)."""
from __future__ import annotations

from typing import Any

from core.strategies.base import StrategySignal

# RiskEngine refuses new entries when raw risk size < this USD (see core/risk/engine.py).
RISK_ENGINE_MIN_APPROVED_SIZE_USD = 25.0


def effective_internal_min_trade_usd(
    profit_cfg: dict | None,
    *,
    single_strategy_mode: str | None = None,
) -> float:
    """
    Default internal minimum USD before ``open_position`` (paper and pre-flight).
    When ``single_strategy_mode == mean_reversion`` (dashboard ``single_strategy`` override)
    and ``mr_only_min_trade_usd`` is set, that lower floor applies; otherwise
    ``internal_min_trade_usd`` applies for all strategies.
    """
    sizing = (profit_cfg or {}).get("sizing") or {}
    base = float(sizing.get("internal_min_trade_usd", 25) or 25)
    mr_floor = sizing.get("mr_only_min_trade_usd")
    if (single_strategy_mode or "").strip() == "mean_reversion" and mr_floor is not None:
        try:
            v = float(mr_floor)
            if v > 0:
                return v
        except (TypeError, ValueError):
            pass
    return max(1.0, base)


def policy_applied_meaningful_shrink(mod_breakdown: dict[str, Any] | None) -> bool:
    """True when Brain V4 sizing modifiers materially reduced notional vs pre-policy base."""
    if not mod_breakdown:
        return False
    try:
        pre = float(mod_breakdown.get("pre_modifier_usd", 0) or 0)
        post = float(mod_breakdown.get("post_modifier_usd", 0) or 0)
    except (TypeError, ValueError):
        return False
    return pre > 1e-9 and post < pre * 0.97


def build_post_sizing_modifier_chain(
    *,
    pre_brain_v4_usd: float,
    post_policy_usd: float,
    after_bot_edge_usd: float,
    after_penalty_tier_usd: float,
    after_anti_freeze_usd: float,
    after_under_risk_usd: float,
    after_tradable_clamp_usd: float,
    after_notional_cap_usd: float | None,
    bot_edge_mult: float,
    penalty_tier_mult: float,
    eff_min_trade_usd: float,
) -> dict[str, Any]:
    """Per-stage USD after each modifier class (for entry_rejected structured logs)."""
    em = float(eff_min_trade_usd)
    chain = {
        "pre_brain_v4_usd": round(float(pre_brain_v4_usd), 4),
        "post_policy_usd": round(float(post_policy_usd), 4),
        "after_bot_edge_usd": round(float(after_bot_edge_usd), 4),
        "after_penalty_tier_usd": round(float(after_penalty_tier_usd), 4),
        "after_anti_freeze_usd": round(float(after_anti_freeze_usd), 4),
        "after_under_risk_usd": round(float(after_under_risk_usd), 4),
        "after_tradable_clamp_usd": round(float(after_tradable_clamp_usd), 4),
        "after_notional_cap_usd": (
            round(float(after_notional_cap_usd), 4) if after_notional_cap_usd is not None else None
        ),
        "effective_min_trade_usd": round(em, 4),
        "implied_policy_mult_vs_pre_brain": (
            round(float(post_policy_usd) / float(pre_brain_v4_usd), 6)
            if float(pre_brain_v4_usd) > 1e-9
            else None
        ),
        "bot_edge_risk_mult": round(float(bot_edge_mult), 4),
        "penalty_tier_mult": round(float(penalty_tier_mult), 4),
        "implied_bot_edge_mult_applied": (
            round(float(after_bot_edge_usd) / float(post_policy_usd), 6)
            if float(post_policy_usd) > 1e-9
            else None
        ),
    }
    stages = [
        ("pre_brain_v4", float(pre_brain_v4_usd)),
        ("brain_v4_policy", float(post_policy_usd)),
        ("bot_edge", float(after_bot_edge_usd)),
        ("penalty_tier", float(after_penalty_tier_usd)),
        ("anti_freeze_exploration", float(after_anti_freeze_usd)),
        ("risk_ceiling_under_risk", float(after_under_risk_usd)),
        ("tradable_floor_clamp", float(after_tradable_clamp_usd)),
    ]
    if after_notional_cap_usd is not None:
        stages.append(("notional_cap", float(after_notional_cap_usd)))
    below = [(name, v) for name, v in stages if v < em - 1e-9]
    chain["first_stage_below_tradable"] = below[0][0] if below else None
    return chain


def infer_primary_compressor_blocking_stage(
    *,
    pre_brain_v4_usd: float,
    post_policy_usd: float,
    after_bot_edge_usd: float,
    after_penalty_tier_usd: float,
    after_anti_freeze_usd: float,
    after_under_risk_usd: float,
    after_tradable_clamp_usd: float,
    final_usd: float,
    eff_min_trade_usd: float,
    notional_cap_applied: bool,
) -> str:
    """Which modifier layer first drove notional below the tradable floor."""
    em = float(eff_min_trade_usd)
    pre = float(pre_brain_v4_usd)
    if float(final_usd) + 1e-9 >= em:
        return ""
    if pre + 1e-9 < em:
        return "pre_brain_already_below_tradable"
    pol = float(post_policy_usd)
    if pol + 1e-9 < em:
        return "brain_v4_policy_below_tradable"
    be = float(after_bot_edge_usd)
    if be + 1e-9 < em:
        return "bot_edge_below_tradable"
    pt = float(after_penalty_tier_usd)
    if pt + 1e-9 < em:
        return "penalty_tier_below_tradable"
    af = float(after_anti_freeze_usd)
    if af + 1e-9 < em:
        return "anti_freeze_below_tradable"
    ur = float(after_under_risk_usd)
    if ur + 1e-9 < em:
        return "risk_ceiling_under_risk_below_tradable"
    cl = float(after_tradable_clamp_usd)
    if cl + 1e-9 < em:
        return "tradable_floor_clamp_unable"
    if notional_cap_applied:
        return "notional_cap_below_tradable"
    return "unknown_below_tradable"


def _pre_brain_stage_compression_rates(
    *,
    post_risk_engine_usd: float,
    after_volatility_guard_usd: float,
    after_confidence_usd: float,
    after_regime_usd: float,
    after_strategy_weight_usd: float,
    after_portfolio_heat_usd: float,
    pre_brain_v4_usd: float,
    entry_combo_mult: float,
) -> list[tuple[str, float]]:
    """Per-hop fractional shrink (0 = no shrink). Order preserved for tie-break."""
    pr = float(post_risk_engine_usd)
    s0 = float(after_volatility_guard_usd)
    s1 = float(after_confidence_usd)
    s2 = float(after_regime_usd)
    s3 = float(after_strategy_weight_usd)
    s4 = float(after_portfolio_heat_usd)
    pre = float(pre_brain_v4_usd)
    combo_m = float(entry_combo_mult)
    out: list[tuple[str, float]] = []
    if pr > 1e-12:
        out.append(("volatility_guard", max(0.0, 1.0 - min(1.0, s0 / pr))))
    if s0 > 1e-12:
        out.append(("confidence_mult", max(0.0, 1.0 - min(1.0, s1 / s0))))
    if s1 > 1e-12:
        out.append(("regime_score", max(0.0, 1.0 - min(1.0, s2 / s1))))
    if s2 > 1e-12:
        out.append(("strategy_weight", max(0.0, 1.0 - min(1.0, s3 / s2))))
    if s3 > 1e-12:
        out.append(("portfolio_heat", max(0.0, 1.0 - min(1.0, s4 / s3))))
    if combo_m < 1.0 - 1e-12 and s4 > 1e-12:
        out.append(("entry_combo", max(0.0, 1.0 - min(1.0, pre / s4))))
    return out


def largest_pre_brain_compressor_from_chain(
    *,
    post_risk_engine_usd: float,
    after_volatility_guard_usd: float,
    after_confidence_usd: float,
    after_regime_usd: float,
    after_strategy_weight_usd: float,
    after_portfolio_heat_usd: float,
    pre_brain_v4_usd: float,
    entry_combo_mult: float,
) -> tuple[str, float]:
    rates = _pre_brain_stage_compression_rates(
        post_risk_engine_usd=post_risk_engine_usd,
        after_volatility_guard_usd=after_volatility_guard_usd,
        after_confidence_usd=after_confidence_usd,
        after_regime_usd=after_regime_usd,
        after_strategy_weight_usd=after_strategy_weight_usd,
        after_portfolio_heat_usd=after_portfolio_heat_usd,
        pre_brain_v4_usd=pre_brain_v4_usd,
        entry_combo_mult=entry_combo_mult,
    )
    if not rates:
        return "none", 0.0
    best_name, best_r = rates[0]
    for name, r in rates[1:]:
        if r > best_r + 1e-12:
            best_name, best_r = name, r
    return best_name, round(float(best_r), 6)


def build_pre_brain_sizing_chain_log(
    *,
    post_risk_engine_usd: float,
    after_volatility_guard_usd: float,
    confidence_mult: float,
    regime_score: float,
    strategy_weight: float,
    portfolio_heat_mult: float,
    entry_combo_mult: float,
    after_dynamic_usd: float,
    after_combo_usd: float,
    pre_brain_v4_usd: float,
    effective_min_trade_usd: float,
) -> dict[str, Any]:
    """
    Full pre-brain USD ladder + largest relative compressor + total shrink vs risk engine output.
    Intermediate steps follow the same order as ``apply_dynamic_sizing`` (then optional combo).
    """
    pr = float(post_risk_engine_usd)
    s0 = round(float(after_volatility_guard_usd), 4)
    s1 = round(s0 * float(confidence_mult), 4)
    s2 = round(s1 * float(regime_score), 4)
    s3 = round(s2 * float(strategy_weight), 4)
    s4 = round(float(after_dynamic_usd), 4)
    pre = round(float(pre_brain_v4_usd), 4)
    eff = round(float(effective_min_trade_usd), 4)
    ratio = round(pre / pr, 6) if pr > 1e-12 else None
    largest, largest_r = largest_pre_brain_compressor_from_chain(
        post_risk_engine_usd=pr,
        after_volatility_guard_usd=s0,
        after_confidence_usd=s1,
        after_regime_usd=s2,
        after_strategy_weight_usd=s3,
        after_portfolio_heat_usd=s4,
        pre_brain_v4_usd=pre,
        entry_combo_mult=float(entry_combo_mult),
    )
    return {
        "post_risk_engine_usd": round(pr, 4),
        "after_volatility_guard_usd": s0,
        "after_confidence_mult_usd": s1,
        "after_regime_score_usd": s2,
        "after_strategy_weight_usd": s3,
        "after_portfolio_heat_usd": s4,
        "after_combo_rounded_usd": round(float(after_combo_usd), 4),
        "pre_brain_v4_usd": pre,
        "effective_min_trade_usd": eff,
        "largest_pre_brain_compressor": largest,
        "largest_pre_brain_compressor_shrink_rate": largest_r,
        "pre_brain_total_shrink_ratio": ratio,
        "multipliers": {
            "confidence_mult": round(float(confidence_mult), 4),
            "regime_score": round(float(regime_score), 4),
            "strategy_weight": round(float(strategy_weight), 4),
            "portfolio_heat_mult": round(float(portfolio_heat_mult), 4),
            "entry_combo_mult": round(float(entry_combo_mult), 4),
        },
    }


def pre_brain_tradability_guard_check(
    *,
    post_risk_engine_usd: float,
    pre_brain_v4_usd: float,
    eff_min_trade_usd: float,
    sizing_cfg: dict[str, Any] | None,
    pre_brain_chain: dict[str, Any],
) -> dict[str, Any]:
    """
    When enabled, reject clearly before Brain V4 if pre-brain is untradable or overly compressed
    vs risk-engine-approved size (avoids silent squeeze to ~2 USD then obscure post-policy reject).

    Config: ``sizing.pre_brain_tradability_guard``::

        enabled: bool
        pre_brain_min_shrink_ratio: float (0 = disable ratio check) — require pre_brain/post_risk >= this
        pre_brain_min_trade_floor_when_risk_valid: float | null — floor = max(eff_min, this) when set
    """
    root = (sizing_cfg or {}).get("pre_brain_tradability_guard") or {}
    if not bool(root.get("enabled", False)):
        return {"ok": True, "trigger": None, "detail": {}}

    pr = float(post_risk_engine_usd)
    pre = float(pre_brain_v4_usd)
    eff = float(eff_min_trade_usd)
    if pr + 1e-9 < float(RISK_ENGINE_MIN_APPROVED_SIZE_USD):
        return {"ok": True, "trigger": None, "detail": {}}

    floor_raw = root.get("pre_brain_min_trade_floor_when_risk_valid")
    if floor_raw is None:
        required_floor = eff
    else:
        try:
            required_floor = max(eff, float(floor_raw))
        except (TypeError, ValueError):
            required_floor = eff

    min_shrink = root.get("pre_brain_min_shrink_ratio")
    try:
        min_shrink_f = float(min_shrink) if min_shrink is not None else 0.0
    except (TypeError, ValueError):
        min_shrink_f = 0.0

    base_detail = {
        "pre_brain_sizing_chain": dict(pre_brain_chain),
        "post_risk_engine_usd": round(pr, 4),
        "pre_brain_v4_usd": round(pre, 4),
        "effective_min_trade_usd": round(eff, 4),
        "required_floor_usd": round(required_floor, 4),
    }

    if pre + 1e-9 < required_floor:
        return {
            "ok": False,
            "trigger": "below_min_trade_floor",
            "detail": {
                **base_detail,
                "message": "pre_brain_v4_usd below required floor (dynamic sizing + combo vs effective/min floor)",
            },
        }

    if min_shrink_f > 1e-12 and pr > 1e-12 and (pre / pr) + 1e-12 < min_shrink_f:
        return {
            "ok": False,
            "trigger": "below_min_shrink_ratio",
            "detail": {
                **base_detail,
                "pre_brain_to_post_risk_ratio": round(pre / pr, 6),
                "pre_brain_min_shrink_ratio": round(min_shrink_f, 6),
                "message": "pre_brain_total_shrink_ratio below pre_brain_min_shrink_ratio (stacked multipliers)",
            },
        }

    return {"ok": True, "trigger": None, "detail": {}}


def build_sizing_stage_diagnostics(
    *,
    post_risk_engine_usd: float,
    size_after_vol: float,
    after_dynamic_usd: float,
    after_combo_usd: float,
    pre_modifier_usd: float,
    post_policy_usd: float,
    post_modifier_usd: float,
    confidence_mult: float,
    regime_score: float,
    strategy_weight: float,
    portfolio_heat_mult: float,
) -> dict[str, float]:
    """Linear decomposition matching ``apply_dynamic_sizing`` factor order."""
    s0 = float(size_after_vol)
    s1 = round(s0 * float(confidence_mult), 4)
    s2 = round(s1 * float(regime_score), 4)
    s3 = round(s2 * float(strategy_weight), 4)
    s4 = round(s3 * float(portfolio_heat_mult), 4)
    return {
        "base_size_usd": round(float(post_risk_engine_usd), 4),
        "after_volatility_size_usd": round(s0, 4),
        "after_confidence_size_usd": s1,
        "after_regime_size_usd": s2,
        "after_strategy_weight_size_usd": s3,
        "after_portfolio_heat_size_usd": s4,
        "after_dynamic_sizing_usd": round(float(after_dynamic_usd), 4),
        "after_combo_size_usd": round(float(after_combo_usd), 4),
        "after_policy_size_usd": round(float(post_policy_usd), 4),
        "final_size_usd": round(float(post_modifier_usd), 4),
    }


def exchange_qty_preview(
    *,
    post_notional_usd: float,
    entry_price: float,
    lot: dict[str, Any],
) -> dict[str, Any]:
    """Rounded qty / notional vs Binance-style LOT_SIZE (for logs; optional)."""
    from core.execution.binance_futures import _quantity_to_string

    ep = float(entry_price or 0)
    out: dict[str, Any] = {
        "min_qty": float(lot.get("minQty") or 0),
        "step_size": str(lot.get("stepSize") or "0.01"),
        "exchange_min_notional": float(lot.get("minNotional") or 0),
    }
    if ep <= 0:
        out["error"] = "invalid_entry_price"
        return out
    qty_raw = float(post_notional_usd) / ep
    qty_str = _quantity_to_string(qty_raw, lot)
    try:
        qty_f = float(qty_str)
    except (TypeError, ValueError):
        qty_f = 0.0
    notional = qty_f * ep
    flags: list[str] = []
    if qty_f <= 0:
        flags.append("ZERO_AFTER_STEP_ROUNDING")
    elif out["min_qty"] > 0 and qty_f + 1e-12 < out["min_qty"]:
        flags.append("BELOW_MIN_QTY")
    elif out["exchange_min_notional"] > 0 and notional + 1e-6 < out["exchange_min_notional"]:
        flags.append("BELOW_EXCHANGE_MIN_NOTIONAL")
    out["qty_raw"] = round(qty_raw, 8)
    out["rounded_qty"] = qty_f
    out["rounded_qty_str"] = qty_str
    out["rounded_notional_usd"] = round(notional, 4)
    out["exchange_flags"] = flags
    return out


def classify_post_sizing_reject(
    *,
    post_modifier_usd: float,
    pre_modifier_usd: float,
    post_policy_usd: float,
    internal_min_trade_usd: float,
    mod_breakdown: dict[str, Any] | None,
    exchange_preview: dict[str, Any] | None,
    modifier_chain: dict[str, Any] | None = None,
    notional_cap_applied: bool = False,
) -> tuple[str, dict[str, Any]]:
    """
    Single primary reason_code for post-sizing reject (replaces generic SIZE_TOO_SMALL_POST_SIZING).

    Priority when ``post_modifier_usd >= internal_min_trade_usd``: exchange lot constraints first.
    When below internal minimum: distinguish policy compression vs plain floor breach.
    """
    post = float(post_modifier_usd)
    internal = float(internal_min_trade_usd)
    pre = float(pre_modifier_usd)
    pol = float(post_policy_usd)
    detail: dict[str, Any] = {
        "required_min_usd": round(internal, 4),
        "final_size_usd": round(post, 4),
        "blocking_stage": "",
    }
    if modifier_chain:
        detail["post_sizing_modifier_chain"] = modifier_chain
        detail["primary_compressor_stage"] = infer_primary_compressor_blocking_stage(
            pre_brain_v4_usd=float(pre_modifier_usd),
            post_policy_usd=float(modifier_chain.get("post_policy_usd") or post_policy_usd),
            after_bot_edge_usd=float(modifier_chain.get("after_bot_edge_usd") or post),
            after_penalty_tier_usd=float(modifier_chain.get("after_penalty_tier_usd") or post),
            after_anti_freeze_usd=float(modifier_chain.get("after_anti_freeze_usd") or post),
            after_under_risk_usd=float(modifier_chain.get("after_under_risk_usd") or post),
            after_tradable_clamp_usd=float(modifier_chain.get("after_tradable_clamp_usd") or post),
            final_usd=post,
            eff_min_trade_usd=internal,
            notional_cap_applied=bool(notional_cap_applied),
        )

    if exchange_preview and "error" not in exchange_preview:
        exf = list(exchange_preview.get("exchange_flags") or [])
        if post >= internal - 1e-9:
            if "ZERO_AFTER_STEP_ROUNDING" in exf:
                detail["blocking_stage"] = "exchange_lot_rounding"
                return "ZERO_AFTER_STEP_ROUNDING", detail
            if "BELOW_MIN_QTY" in exf:
                detail["blocking_stage"] = "exchange_min_qty"
                return "BELOW_MIN_QTY", detail
            if "BELOW_EXCHANGE_MIN_NOTIONAL" in exf:
                detail["blocking_stage"] = "exchange_min_notional"
                return "BELOW_EXCHANGE_MIN_NOTIONAL", detail

    # Callers normally only classify when post < internal; if not, avoid mislabeled codes.
    if post >= internal - 1e-9:
        detail["blocking_stage"] = "internal_min_satisfied_unexpected_classify"
        return "SIZING_CLASSIFY_UNEXPECTED_GE_MIN", detail

    policy_shrank = (pre >= internal * 0.95) and (pol < pre * 0.88)
    brain_shrank = policy_applied_meaningful_shrink(mod_breakdown)
    viable_pre_brain = pre >= internal * 0.95
    below_final = post < internal - 1e-9

    if modifier_chain and viable_pre_brain and below_final:
        pcss = str(detail.get("primary_compressor_stage") or "")
        if pcss and pcss != "pre_brain_already_below_tradable":
            detail["blocking_stage"] = pcss
            return "REDUCED_TOO_MUCH_BY_POLICY", detail

    if (policy_shrank or brain_shrank) and viable_pre_brain:
        pcss = str(detail.get("primary_compressor_stage") or "")
        detail["blocking_stage"] = (
            pcss
            if pcss
            else "brain_v4_policy_and_or_bot_edge_after_viable_size"
        )
        return "REDUCED_TOO_MUCH_BY_POLICY", detail

    detail["blocking_stage"] = "below_internal_min_trade_usd"
    return "BELOW_INTERNAL_MIN_TRADE_USD", detail


def diagnose_size_too_small(
    *,
    post_risk_engine_usd: float,
    size_after_vol: float,
    after_dynamic_usd: float,
    pre_policy_usd: float,
    post_policy_usd: float,
    post_modifier_usd: float,
    estimate_max_from_risk_usd: float,
    min_notional_usd: float,
    signal: StrategySignal,
    entry_combo_mult: float,
    confidence_mult: float,
    regime_score: float,
    strategy_weight: float,
    portfolio_heat_mult: float,
    bot_edge_mult: float,
    mod_breakdown: dict[str, Any] | None,
) -> dict[str, Any]:
    ep = float(signal.entry_price or 0)
    sl = signal.stop_loss
    stop_dist_pct = 0.0
    if ep > 0 and sl is not None:
        stop_dist_pct = abs(ep - float(sl)) / ep

    flags: list[str] = []
    primary = "UNKNOWN"

    buffer = 2.0
    if estimate_max_from_risk_usd < (min_notional_usd + buffer):
        flags.append("risk_model_max_below_min_notional")
        primary = "RISK_OR_STOP_TOO_WIDE_FOR_MIN_SIZE"
        if stop_dist_pct >= 0.04:
            flags.append("wide_stop_distance_pct")

    vol_shrink = size_after_vol < post_risk_engine_usd * 0.92 and size_after_vol < post_risk_engine_usd
    if vol_shrink and post_risk_engine_usd >= min_notional_usd:
        flags.append("volatility_guard_shrank_size")

    dyn_shrink = after_dynamic_usd < size_after_vol * 0.92
    if dyn_shrink:
        flags.append("dynamic_sizing_shrank")

    combo_shrink = entry_combo_mult < 0.999
    if combo_shrink:
        flags.append("entry_combo_multiplier_lt_1")

    pre_pol = float(pre_policy_usd)
    pol_shrink = post_policy_usd < pre_pol * 0.92
    if pol_shrink or (mod_breakdown and len(mod_breakdown) > 0):
        flags.append("brain_v4_policy_sizing")

    edge_shrink = bot_edge_mult < 0.999
    if edge_shrink:
        flags.append("bot_edge_risk_mult")

    chain = post_modifier_usd < min_notional_usd
    if chain and primary == "UNKNOWN":
        primary = "MULTIPLIERS_REDUCED_BELOW_MIN_NOTIONAL"
    if chain and estimate_max_from_risk_usd >= (min_notional_usd + buffer) and primary != "RISK_OR_STOP_TOO_WIDE_FOR_MIN_SIZE":
        if not flags:
            flags.append("multiplier_chain_only")
        primary = "MULTIPLIERS_REDUCED_BELOW_MIN_NOTIONAL"

    return {
        "primary_cause": primary,
        "flags": flags,
        "stop_distance_pct": round(stop_dist_pct, 6),
        "multipliers_applied": {
            "entry_combo_mult": round(float(entry_combo_mult), 4),
            "confidence_mult": round(float(confidence_mult), 4),
            "regime_score": round(float(regime_score), 4),
            "strategy_weight": round(float(strategy_weight), 4),
            "portfolio_heat_mult": round(float(portfolio_heat_mult), 4),
            "bot_edge_mult": round(float(bot_edge_mult), 4),
        },
        "usd_stages_vs_min": {
            "min_notional_usd": float(min_notional_usd),
            "estimate_max_from_risk_usd": round(float(estimate_max_from_risk_usd), 4),
            "post_risk_engine_usd": round(float(post_risk_engine_usd), 4),
            "post_all_modifiers_usd": round(float(post_modifier_usd), 4),
        },
    }
