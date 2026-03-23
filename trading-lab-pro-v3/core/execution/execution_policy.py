"""
Execution policy v2 (feature-flagged): soft-pass entry confirmation, cooldown bypass, tradability rescue.
Khi ``enabled: false`` → helpers trả False / tier ``normal``; không đổi hành vi legacy.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
_CONFIG_PATH = _ROOT / "config" / "execution_policy.v1.json"

_DEFAULT: dict[str, Any] = {
    "version": 1,
    "enabled": False,
    "tier_thresholds": {
        "strong_min_confidence": 0.82,
        "strong_min_effective_signal_score": 0.0,
        "top_priority_min_advisory_score": 0.88,
        "strong": {
            "global_min_confidence": 0.82,
            "global_min_effective_signal_score": 0.0,
            "by_strategy": {},
        },
        "top_priority": {
            "min_advisory_score": 0.88,
            "advisory_max_age_seconds": 0,
            "require_advisory_match": True,
            "allow_symbol_only_fallback": False,
            "symbol_only_min_effective_signal_score": 0.85,
            "symbol_only_min_opportunity_score": 0.88,
        },
    },
    "entry_confirmation": {
        "soft_pass_weak_body": {
            "enabled": True,
            "allow_tiers": ["strong", "top_priority"],
            "min_effective_signal_score": 0.72,
        },
        "soft_pass_low_volume_spike": {
            "enabled": True,
            "allow_tiers": ["strong", "top_priority"],
            "min_effective_signal_score": 0.74,
        },
        "high_planned_r_soft_pass": {
            "enabled": True,
            "allow_tiers": ["strong", "top_priority"],
            "min_planned_r_multiple": 0.7,
            "score_relax_below_gate": 0.05,
            "size_mult": 0.55,
        },
    },
    "cooldown": {
        "strong_bypass": {
            "enabled": True,
            "allow_tiers": ["top_priority"],
            "min_effective_signal_score": 0.78,
            "min_planned_r_multiple": 0.82,
            "window_seconds": 3600,
            "max_bypasses_per_symbol_per_window": 2,
        }
    },
    "tradability_rescue": {
        "enabled": True,
        "allow_tiers": ["top_priority"],
        "allow_only_tier": "top_priority",
        "rescue_floor_usd": 10.0,
        "hard_min_mult_vs_eff": 0.92,
        "only_trigger_below_min_trade_floor": True,
        "strong_rescue": {
            "enabled": False,
            "min_planned_r_multiple": 0.7,
            "always_allow_clamp_strong_tier": False,
        },
    },
    "diagnostics": {
        "log_activation_events": True,
    },
}


def _deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_execution_policy() -> dict[str, Any]:
    cfg = dict(_DEFAULT)
    if not _CONFIG_PATH.exists():
        return cfg
    try:
        raw = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            cfg = _deep_merge(cfg, raw)
    except Exception:
        pass
    return cfg


def is_execution_policy_enabled() -> bool:
    return bool(load_execution_policy().get("enabled"))


def _norm_sym(s: str) -> str:
    return (s or "").strip().upper()


def _eff_signal_score(signal: Any) -> float:
    try:
        from core.profit.bot_edge_controller import effective_signal_score

        return float(effective_signal_score(signal))
    except Exception:
        return float(getattr(signal, "confidence", 0) or 0)


def _eff_signal_score_and_meta(signal: Any) -> tuple[float, dict[str, Any]]:
    q = getattr(signal, "quality_score", None)
    c_raw = getattr(signal, "confidence", 0) or 0
    try:
        c = float(c_raw)
    except (TypeError, ValueError):
        c = 0.0
    try:
        from core.profit.bot_edge_controller import effective_signal_score

        eff = float(effective_signal_score(signal))
    except Exception:
        eff = c
    src = "quality_max_confidence" if q is not None else "confidence_only"
    return eff, {
        "has_quality_score": q is not None,
        "effective_signal_score_source": src,
        "confidence_raw": c,
    }


def _tier_diag_score_bucket(v: float) -> str:
    if v < 0.50:
        return "lt_0.50"
    if v < 0.60:
        return "0.50_0.60"
    if v < 0.70:
        return "0.60_0.70"
    if v < 0.80:
        return "0.70_0.80"
    if v < 0.90:
        return "0.80_0.90"
    return "gte_0.90"


def _confidence_bucket_tier_diag(c: float) -> str:
    if c < 0.50:
        return "lt_0.50"
    if c < 0.65:
        return "0.50_0.65"
    if c < 0.75:
        return "0.65_0.75"
    return "gte_0.75"


def _merge_strong_thresholds(th: dict[str, Any]) -> dict[str, Any]:
    root_c = float(th.get("strong_min_confidence", 0.82) or 0.82)
    root_e = float(th.get("strong_min_effective_signal_score", 0.0) or 0.0)
    inner = th.get("strong") if isinstance(th.get("strong"), dict) else {}
    by_s = inner.get("by_strategy") if isinstance(inner.get("by_strategy"), dict) else {}
    return {
        "global_min_confidence": float(inner.get("global_min_confidence", root_c) or root_c),
        "global_min_effective_signal_score": float(
            inner.get("global_min_effective_signal_score", root_e) or root_e
        ),
        "by_strategy": dict(by_s),
    }


def _merge_top_priority_thresholds(th: dict[str, Any]) -> dict[str, Any]:
    legacy = float(th.get("top_priority_min_advisory_score", 0.88) or 0.88)
    inner = th.get("top_priority") if isinstance(th.get("top_priority"), dict) else {}
    return {
        "min_advisory_score": float(inner.get("min_advisory_score", legacy) or legacy),
        "advisory_max_age_seconds": max(0, int(inner.get("advisory_max_age_seconds", 0) or 0)),
        "require_advisory_match": bool(inner.get("require_advisory_match", True)),
        "allow_symbol_only_fallback": bool(inner.get("allow_symbol_only_fallback", False)),
        "symbol_only_min_effective_signal_score": float(
            inner.get("symbol_only_min_effective_signal_score", 0.85) or 0.85
        ),
        "symbol_only_min_opportunity_score": float(
            inner.get("symbol_only_min_opportunity_score", legacy) or legacy
        ),
    }


def _strong_thresholds_for_strategy(strategy_name: str, strong_cfg: dict[str, Any]) -> tuple[float, float]:
    g_c = float(strong_cfg["global_min_confidence"])
    g_e = float(strong_cfg["global_min_effective_signal_score"])
    raw = (strategy_name or "").strip()
    by_s = strong_cfg.get("by_strategy") or {}
    if not raw or not isinstance(by_s, dict):
        return g_c, g_e
    ov = by_s.get(raw)
    if ov is None:
        ov = by_s.get(raw.replace(" ", "_"))
    if not isinstance(ov, dict):
        return g_c, g_e
    min_c = float(ov["min_confidence"]) if "min_confidence" in ov else g_c
    min_e = float(ov["min_effective_signal_score"]) if "min_effective_signal_score" in ov else g_e
    return min_c, min_e


def _advisory_freshness_age_seconds(adv: dict[str, Any] | None, persist_path: Path) -> float | None:
    now = time.time()
    if isinstance(adv, dict):
        u = adv.get("persisted_at_unix")
        if u is not None:
            try:
                return max(0.0, now - float(u))
            except (TypeError, ValueError):
                pass
    if persist_path.exists():
        try:
            return max(0.0, now - persist_path.stat().st_mtime)
        except OSError:
            return None
    return None


def resolve_execution_priority_tier_with_trace(
    *,
    symbol: str,
    strategy_name: str,
    signal: Any | None,
) -> tuple[str, dict[str, Any]]:
    """
    Returns (tier, trace) where trace is safe to log under execution_policy_activation / tier_resolver_eval.
    """
    pol = load_execution_policy()
    sym_u = _norm_sym(symbol)
    strat = (strategy_name or "").strip()
    trace: dict[str, Any] = {
        "resolved_tier": "normal",
        "symbol": sym_u,
        "strategy_name": strat,
        "policy_enabled": bool(pol.get("enabled")),
        "signal_none": signal is None,
        "penalty_tier_at_resolver": None,
        "note_penalty_tier": "penalty_engine applies after tier resolve in entry pipeline",
    }
    if not pol.get("enabled"):
        trace["tier_resolver_denied_reason"] = "policy_disabled"
        trace["top_priority_denied_reason"] = "policy_disabled"
        trace["strong_denied_reasons"] = ["policy_disabled"]
        trace["funnel_strong_eval_seen"] = False
        trace["funnel_top_eval_seen"] = False
        return "normal", trace

    if signal is None:
        trace["tier_resolver_denied_reason"] = "signal_none"
        trace["top_priority_denied_reason"] = "signal_none"
        trace["strong_denied_reasons"] = ["signal_none"]
        trace["funnel_strong_eval_seen"] = False
        trace["funnel_top_eval_seen"] = False
        return "normal", trace

    th = pol.get("tier_thresholds") or {}
    strong_cfg = _merge_strong_thresholds(th)
    tp_cfg = _merge_top_priority_thresholds(th)
    min_c, min_e = _strong_thresholds_for_strategy(strat, strong_cfg)
    eff_sc, eff_meta = _eff_signal_score_and_meta(signal)
    conf = float(getattr(signal, "confidence", 0) or 0)

    trace.update(
        {
            "effective_signal_score": round(eff_sc, 6),
            "confidence": round(conf, 6),
            "score_bucket": _tier_diag_score_bucket(eff_sc),
            "confidence_bucket": _confidence_bucket_tier_diag(conf),
            "strong_min_confidence_used": round(min_c, 6),
            "strong_min_effective_signal_score_used": round(min_e, 6),
            "top_priority_min_advisory_score_used": round(tp_cfg["min_advisory_score"], 6),
            **eff_meta,
        }
    )

    conf_pass = conf + 1e-12 >= min_c
    score_pass = min_e > 1e-12 and eff_sc + 1e-12 >= min_e
    tier_strong = conf_pass or score_pass
    trace["strong_pass_via_confidence"] = conf_pass
    trace["strong_pass_via_effective_signal_score"] = score_pass
    trace["funnel_strong_eval_seen"] = True
    trace["funnel_strong_score_pass_n"] = 1 if score_pass else 0
    trace["funnel_strong_confidence_pass_n"] = 1 if conf_pass else 0

    strong_denied: list[str] = []
    if not conf_pass:
        strong_denied.append("confidence_below_strong_threshold")
    if min_e > 1e-12 and not score_pass:
        strong_denied.append("score_below_strong_threshold")
    trace["strong_denied_reasons"] = [] if tier_strong else strong_denied

    # --- top_priority (before strong; same as legacy order) ---
    trace["funnel_top_eval_seen"] = True
    trace["funnel_advisory_candidates_seen_n"] = 0
    trace["funnel_advisory_best_matched_signal_n"] = 0
    trace["funnel_advisory_best_score_pass_n"] = 0
    trace["funnel_top_priority_assigned_n"] = 0
    trace["advisory_match_kind"] = "none"
    trace["advisory_best_opportunity_score"] = None
    trace["advisory_age_seconds"] = None
    trace["advisory_stale"] = False
    top_denied: str | None = None

    if not tp_cfg["require_advisory_match"]:
        top_denied = "advisory_match_not_required"
    else:
        try:
            from core.system_v10.advisory_router import _default_persist_path, read_last_advisory_decision

            persist_path = _default_persist_path()
            # Call without path so callers/monkeypatches match legacy `read_last_advisory_decision()`.
            adv = read_last_advisory_decision() or {}
            ab = adv.get("advisory_best_candidate")
            age = _advisory_freshness_age_seconds(adv if isinstance(adv, dict) else None, persist_path)
            trace["advisory_age_seconds"] = round(age, 3) if age is not None else None

            if not isinstance(ab, dict) or not str(ab.get("symbol") or "").strip():
                top_denied = "missing_advisory_context"
            else:
                trace["funnel_advisory_candidates_seen_n"] = 1
                ab_sym = _norm_sym(str(ab.get("symbol") or ""))
                ab_st = str(ab.get("strategy") or "").strip()
                fs = float(ab.get("final_opportunity_score") or 0)
                trace["advisory_best_opportunity_score"] = round(fs, 6)
                trace["advisory_chosen_from_list"] = ab.get("chosen_from_list")

                max_age = int(tp_cfg["advisory_max_age_seconds"] or 0)
                stale = bool(max_age > 0 and age is not None and age > float(max_age))
                trace["advisory_stale"] = stale

                sym_match = ab_sym == sym_u
                strat_match = ab_st == strat

                if stale:
                    top_denied = "advisory_stale"
                elif sym_match and strat_match:
                    trace["funnel_advisory_best_matched_signal_n"] = 1
                    trace["advisory_match_kind"] = "symbol_and_strategy"
                    if fs + 1e-12 >= float(tp_cfg["min_advisory_score"]):
                        trace["funnel_advisory_best_score_pass_n"] = 1
                        trace["funnel_top_priority_assigned_n"] = 1
                        trace["resolved_tier"] = "top_priority"
                        trace["top_priority_denied_reason"] = None
                        trace["tier_resolver_denied_reason"] = None
                        return "top_priority", trace
                    top_denied = "advisory_score_below_top_threshold"
                    trace["advisory_would_qualify_if_threshold"] = fs
                elif (
                    tp_cfg["allow_symbol_only_fallback"]
                    and sym_match
                    and not strat_match
                    and not stale
                ):
                    trace["advisory_match_kind"] = "matched_by_symbol_only"
                    need_eff = float(tp_cfg["symbol_only_min_effective_signal_score"])
                    need_opp = float(tp_cfg["symbol_only_min_opportunity_score"])
                    if eff_sc + 1e-12 >= need_eff and fs + 1e-12 >= need_opp:
                        trace["funnel_advisory_best_matched_signal_n"] = 1
                        trace["funnel_advisory_best_score_pass_n"] = 1
                        trace["funnel_top_priority_assigned_n"] = 1
                        trace["resolved_tier"] = "top_priority"
                        trace["top_priority_denied_reason"] = None
                        trace["tier_resolver_denied_reason"] = None
                        trace["symbol_only_fallback_applied"] = True
                        return "top_priority", trace
                    top_denied = "advisory_not_matched"
                    trace["symbol_only_fallback_failed"] = {
                        "need_min_effective_signal_score": need_eff,
                        "need_min_opportunity_score": need_opp,
                    }
                elif not sym_match:
                    top_denied = "advisory_not_matched"
                else:
                    top_denied = "advisory_not_matched"
        except Exception:
            top_denied = "missing_advisory_context"

    trace["top_priority_denied_reason"] = top_denied
    trace["funnel_top_priority_denied_reason"] = top_denied

    if tier_strong:
        trace["resolved_tier"] = "strong"
        trace["funnel_strong_assigned_n"] = 1
        trace["tier_resolver_denied_reason"] = None
        return "strong", trace

    trace["funnel_strong_assigned_n"] = 0
    trace["tier_resolver_denied_reason"] = (
        (strong_denied[0] if strong_denied else None) or top_denied or "other"
    )
    return "normal", trace


def resolve_execution_priority_tier(
    *,
    symbol: str,
    strategy_name: str,
    signal: Any | None,
) -> str:
    return resolve_execution_priority_tier_with_trace(
        symbol=symbol,
        strategy_name=strategy_name,
        signal=signal,
    )[0]


def _tier_allowed(tier: str, allow: list[Any]) -> bool:
    a = [str(x).strip() for x in (allow or []) if str(x).strip()]
    return tier in a


def _tradability_rescue_allow_tiers(tr: dict[str, Any]) -> list[str]:
    allow = list(tr.get("allow_tiers") or [])
    if not allow:
        only = str(tr.get("allow_only_tier") or "top_priority").strip()
        allow = [only] if only else []
    return [str(x).strip() for x in allow if str(x).strip()]


def _planned_r_from_signal(signal: Any | None) -> float | None:
    if signal is None:
        return None
    try:
        from core.risk.trade_r_metrics import planned_r_multiple as _prm

        v = _prm(signal)
        return float(v) if v is not None else None
    except Exception:
        return None


def _maybe_soft_pass_high_planned_r(
    *,
    gate_label: str,
    tier: str,
    signal: Any | None,
    base_need: float,
) -> tuple[bool, dict[str, Any]]:
    pol = load_execution_policy()
    hp = (pol.get("entry_confirmation") or {}).get("high_planned_r_soft_pass") or {}
    if not pol.get("enabled") or not hp.get("enabled", True):
        return False, {}
    if signal is None:
        return False, {"denial_reason": "signal_none"}
    allow = list(hp.get("allow_tiers") or ["strong", "top_priority"])
    if not _tier_allowed(tier, allow):
        return False, {"denial_reason": "tier_not_allowed_high_pr", "tier": tier}
    relax = float(hp.get("score_relax_below_gate", 0.05) or 0)
    min_pr = float(hp.get("min_planned_r_multiple", 0.7) or 0)
    eff = _eff_signal_score(signal)
    if eff + 1e-9 < base_need - relax:
        return False, {
            "denial_reason": "score_too_low_high_pr_path",
            "had_effective_signal_score": eff,
            "need_relaxed": base_need - relax,
        }
    pr = _planned_r_from_signal(signal)
    if pr is None:
        return False, {"denial_reason": "planned_r_unavailable"}
    if float(pr) + 1e-9 < min_pr:
        return False, {
            "denial_reason": "planned_r_too_low_high_pr_path",
            "had_planned_r_multiple": float(pr),
            "need": min_pr,
        }
    try:
        sm = float(hp.get("size_mult", 0.4) or 0.4)
    except (TypeError, ValueError):
        sm = 0.4
    sm = max(0.05, min(1.0, sm))
    return True, {
        "execution_policy": "v1",
        "soft_pass": gate_label,
        "soft_pass_variant": "high_planned_r_soft_pass",
        "tier": tier,
        "effective_signal_score": round(eff, 4),
        "planned_r_multiple": round(float(pr), 4),
        "score_gate_relax_applied": relax,
        "base_need": base_need,
        "size_mult": sm,
        "denial_reason": None,
    }


def should_soft_pass_weak_body(
    *,
    tier: str,
    signal: Any | None,
) -> tuple[bool, dict[str, Any]]:
    pol = load_execution_policy()
    if not pol.get("enabled"):
        return False, {"denial_reason": "policy_disabled"}
    if signal is None:
        return False, {"denial_reason": "signal_none"}
    sec = (pol.get("entry_confirmation") or {}).get("soft_pass_weak_body") or {}
    if not sec.get("enabled", True):
        return False, {"denial_reason": "soft_gate_disabled"}
    allow = list(sec.get("allow_tiers") or [])
    if not _tier_allowed(tier, allow):
        return False, {"denial_reason": "tier_not_allowed", "tier": tier, "allow_tiers": allow}
    need = float(sec.get("min_effective_signal_score", 0.72) or 0)
    eff = _eff_signal_score(signal)
    if eff + 1e-9 < need:
        ok_hp, meta_hp = _maybe_soft_pass_high_planned_r(
            gate_label="ENTRY_WEAK_BODY",
            tier=tier,
            signal=signal,
            base_need=need,
        )
        if ok_hp:
            return True, meta_hp
        return False, {
            "denial_reason": "score_too_low",
            "had_effective_signal_score": eff,
            "need": need,
        }
    return True, {
        "execution_policy": "v1",
        "soft_pass": "ENTRY_WEAK_BODY",
        "tier": tier,
        "effective_signal_score": round(eff, 4),
        "denial_reason": None,
    }


def should_soft_pass_low_volume_spike(
    *,
    tier: str,
    signal: Any | None,
) -> tuple[bool, dict[str, Any]]:
    pol = load_execution_policy()
    if not pol.get("enabled"):
        return False, {"denial_reason": "policy_disabled"}
    if signal is None:
        return False, {"denial_reason": "signal_none"}
    sec = (pol.get("entry_confirmation") or {}).get("soft_pass_low_volume_spike") or {}
    if not sec.get("enabled", True):
        return False, {"denial_reason": "soft_gate_disabled"}
    allow = list(sec.get("allow_tiers") or [])
    if not _tier_allowed(tier, allow):
        return False, {"denial_reason": "tier_not_allowed", "tier": tier, "allow_tiers": allow}
    need = float(sec.get("min_effective_signal_score", 0.74) or 0)
    eff = _eff_signal_score(signal)
    if eff + 1e-9 < need:
        ok_hp, meta_hp = _maybe_soft_pass_high_planned_r(
            gate_label="ENTRY_LOW_VOLUME_SPIKE",
            tier=tier,
            signal=signal,
            base_need=need,
        )
        if ok_hp:
            return True, meta_hp
        return False, {
            "denial_reason": "score_too_low",
            "had_effective_signal_score": eff,
            "need": need,
        }
    return True, {
        "execution_policy": "v1",
        "soft_pass": "ENTRY_LOW_VOLUME_SPIKE",
        "tier": tier,
        "effective_signal_score": round(eff, 4),
        "denial_reason": None,
    }


_bypass_log: dict[str, list[float]] = {}


def try_cooldown_policy_bypass(
    *,
    symbol: str,
    tier: str,
    signal: Any | None,
    planned_r_multiple_val: float | None,
) -> tuple[bool, dict[str, Any]]:
    pol = load_execution_policy()
    if not pol.get("enabled"):
        return False, {"denial_reason": "policy_disabled"}
    if planned_r_multiple_val is not None and float(planned_r_multiple_val) + 1e-9 >= 0.75:
        return True, {
            "execution_policy": "v1",
            "cooldown_bypass": True,
            "tier": tier,
            "bypass_variant": "planned_r_fastpath",
            "planned_r_multiple": float(planned_r_multiple_val),
            "denial_reason": None,
        }
    if signal is None:
        return False, {"denial_reason": "signal_none"}
    cb = (pol.get("cooldown") or {}).get("strong_bypass") or {}
    if not cb.get("enabled", True):
        return False, {"denial_reason": "cooldown_bypass_disabled"}
    allow = list(cb.get("allow_tiers") or [])
    if not _tier_allowed(tier, allow):
        return False, {"denial_reason": "tier_not_allowed", "tier": tier, "allow_tiers": allow}
    need_sc = float(cb.get("min_effective_signal_score", 0.78) or 0)
    eff_sc = _eff_signal_score(signal)
    if eff_sc + 1e-9 < need_sc:
        return False, {
            "denial_reason": "score_too_low",
            "had_effective_signal_score": eff_sc,
            "need": need_sc,
        }
    need_pr = float(cb.get("min_planned_r_multiple", 0.82) or 0)
    if planned_r_multiple_val is None:
        return False, {"denial_reason": "planned_r_multiple_required_for_bypass"}
    if float(planned_r_multiple_val) + 1e-9 < need_pr:
        return False, {
            "denial_reason": "planned_r_too_low",
            "had_planned_r_multiple": float(planned_r_multiple_val),
            "need": need_pr,
        }
    win = int(cb.get("window_seconds", 3600) or 3600)
    cap = max(1, int(cb.get("max_bypasses_per_symbol_per_window", 2) or 2))
    sym_u = _norm_sym(symbol)
    now = time.time()
    lst = [t for t in _bypass_log.get(sym_u, []) if now - t <= win]
    if len(lst) >= cap:
        return False, {
            "denial_reason": "rate_limit_exceeded",
            "cap": cap,
            "window_seconds": win,
        }
    lst.append(now)
    _bypass_log[sym_u] = lst
    return True, {
        "execution_policy": "v1",
        "cooldown_bypass": True,
        "tier": tier,
        "window_seconds": win,
        "bypass_index_in_window": len(lst),
        "denial_reason": None,
    }


def apply_tradability_rescue_decision(
    *,
    tier: str,
    pre_brain_v4_usd: float,
    eff_min_trade_usd: float,
    required_floor: float,
    trigger: str,
    planned_r_multiple: float | None = None,
    post_risk_engine_usd: float | None = None,
) -> tuple[bool, dict[str, Any]]:
    """
    - ``top_priority``: qua khi pre_brain trong [rescue_floor, required_floor) và đủ hard_floor (legacy).
    - ``strong`` (khi bật ``strong_rescue``): nếu planned_R đủ cao và risk engine còn headroom ≥ floor,
      clamp pre_brain lên ``required_floor``.
    """
    pol = load_execution_policy()
    tr = pol.get("tradability_rescue") or {}
    if not pol.get("enabled") or not tr.get("enabled", True):
        return False, {}
    if trigger != "below_min_trade_floor":
        return False, {}
    allow = _tradability_rescue_allow_tiers(tr)
    if not _tier_allowed(tier, allow):
        return False, {}

    pre = float(pre_brain_v4_usd)
    eff = float(eff_min_trade_usd)
    req = float(required_floor)
    if pre + 1e-9 >= req:
        return False, {}

    # Strong: clamp toward floor when planned R is high and risk ceiling allows it
    if tier == "strong":
        sr = tr.get("strong_rescue") if isinstance(tr.get("strong_rescue"), dict) else {}
        if not bool(sr.get("enabled", False)):
            return False, {}
        always_strong = bool(sr.get("always_allow_clamp_strong_tier", False))
        min_pr = float(sr.get("min_planned_r_multiple", 0.7) or 0.7)
        if not always_strong:
            if planned_r_multiple is None or float(planned_r_multiple) + 1e-9 < min_pr:
                return False, {
                    "reason": "strong_rescue_planned_r_too_low",
                    "min_planned_r_multiple": min_pr,
                }
        if post_risk_engine_usd is None:
            return False, {"reason": "strong_rescue_post_risk_required"}
        prisk = float(post_risk_engine_usd)
        if prisk + 1e-9 < req:
            return False, {
                "reason": "strong_rescue_post_risk_below_floor",
                "post_risk_engine_usd": round(prisk, 4),
                "required_floor_usd": round(req, 4),
            }
        return True, {
            "tradability_rescue": True,
            "variant": "strong_planned_r_clamp",
            "tier": tier,
            "pre_brain_v4_usd": round(pre, 4),
            "required_floor_usd": round(req, 4),
            "clamp_pre_brain_usd": round(req, 4),
            "planned_r_multiple": float(planned_r_multiple) if planned_r_multiple is not None else None,
            "strong_rescue_always_tier": always_strong,
        }

    # Legacy band rescue (top_priority)
    if tier != "top_priority":
        return False, {}
    mult = float(tr.get("hard_min_mult_vs_eff", 0.92) or 0.92)
    mult = max(0.5, min(1.0, mult))
    hard_floor = max(1e-9, eff * mult)
    rescue_floor = max(hard_floor, float(tr.get("rescue_floor_usd", 10.0) or 10.0))
    if pre + 1e-9 < hard_floor:
        return False, {"reason": "hard_safety_block", "hard_floor_usd": round(hard_floor, 4)}
    if pre + 1e-9 < rescue_floor:
        return False, {
            "reason": "pre_below_rescue_floor",
            "rescue_floor_usd": round(rescue_floor, 4),
            "pre_brain_v4_usd": round(pre, 4),
        }
    return True, {
        "tradability_rescue": True,
        "variant": "top_priority_band",
        "tier": tier,
        "pre_brain_v4_usd": round(pre, 4),
        "required_floor_usd": round(req, 4),
        "rescue_floor_usd": round(rescue_floor, 4),
        "hard_floor_usd": round(hard_floor, 4),
    }


__all__ = [
    "apply_tradability_rescue_decision",
    "is_execution_policy_enabled",
    "load_execution_policy",
    "resolve_execution_priority_tier",
    "resolve_execution_priority_tier_with_trace",
    "should_soft_pass_low_volume_spike",
    "should_soft_pass_weak_body",
    "try_cooldown_policy_bypass",
]
