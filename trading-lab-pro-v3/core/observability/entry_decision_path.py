"""
Unified entry decision trace: gate events → penalty aggregate → tier → execution hints.
Anti-freeze §2 — dùng cùng penalty_engine config trong anti_freeze.v1.json.
"""
from __future__ import annotations

from typing import Any

from core.observability.anti_freeze_metrics import load_anti_freeze_config
from core.observability.penalty_engine import accumulate_penalties, load_penalty_engine_config


def init_penalty_accumulator(signal: Any) -> None:
    signal.entry_penalty_items = []
    signal.entry_gate_events = []


def append_penalty(signal: Any, reason_code: str, penalty: float, *, stage: str, details: dict | None = None) -> None:
    if not hasattr(signal, "entry_penalty_items") or signal.entry_penalty_items is None:
        signal.entry_penalty_items = []
    if not hasattr(signal, "entry_gate_events") or signal.entry_gate_events is None:
        signal.entry_gate_events = []
    signal.entry_penalty_items.append((reason_code, float(penalty)))
    ev: dict[str, Any] = {"stage": stage, "reason_code": reason_code, "penalty": float(penalty), "outcome": "soft_fail"}
    if details:
        ev["details"] = details
    signal.entry_gate_events.append(ev)


def finalize_entry_penalty_path(
    signal: Any,
    *,
    base_score: float,
    af_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Aggregate penalties on signal; set penalty_tier_size_mult, exploration_quota_tag, entry_decision_trace.
    Returns {"ok": bool, "reject": dict|None, "trace": dict}.
    """
    root = af_cfg if af_cfg is not None else load_anti_freeze_config()
    pe = load_penalty_engine_config(root)
    trace: dict[str, Any] = {
        "candidate": {
            "symbol": getattr(signal, "symbol", None),
            "strategy_name": getattr(signal, "strategy_name", None),
            "side": getattr(signal, "side", None),
        },
        "gate_events": list(getattr(signal, "entry_gate_events", None) or []),
        "penalty_items": [],
        "penalty_aggregate": None,
        "tier": None,
        "execution_action": "open_normal",
        "penalty_tier_size_mult": 1.0,
    }
    if not pe.get("enabled"):
        trace["tier"] = "A"
        setattr(signal, "penalty_tier_size_mult", 1.0)
        setattr(signal, "exploration_quota_tag", False)
        trace["execution_action"] = "open_normal"
        setattr(signal, "entry_decision_trace", trace)
        return {"ok": True, "reject": None, "trace": trace}

    items = list(getattr(signal, "entry_penalty_items", None) or [])
    trace["penalty_items"] = [{"code": c, "penalty": p} for c, p in items]
    if not items:
        trace["tier"] = "A"
        setattr(signal, "penalty_tier_size_mult", 1.0)
        setattr(signal, "exploration_quota_tag", False)
        trace["execution_action"] = "open_normal"
        setattr(signal, "entry_decision_trace", trace)
        return {"ok": True, "reject": None, "trace": trace}

    try:
        b = float(base_score)
    except (TypeError, ValueError):
        b = float(pe.get("base_score_fallback", 0.65) or 0.65)
    b = max(0.0, min(1.0, b))
    agg = accumulate_penalties(b, items)
    tier = str(agg.get("tier") or "A")
    trace["penalty_aggregate"] = agg
    trace["tier"] = tier

    tier_b = float(pe.get("tier_b_size_mult", 0.88) or 0.88)
    tier_c = float(pe.get("tier_c_size_mult", 0.5) or 0.5)
    tag_c = bool((root.get("exploration_quota") or {}).get("tag_tier_c", True))

    if tier == "D":
        trace["execution_action"] = "reject"
        setattr(signal, "penalty_tier_size_mult", 0.0)
        setattr(signal, "exploration_quota_tag", False)
        pl = {
            "penalty_aggregate": agg,
            "gate_events": trace["gate_events"],
            "native_signal": {
                "setup_quality": getattr(signal, "setup_quality", None),
                "entry_style": getattr(signal, "entry_style", None),
                "extension_score": getattr(signal, "extension_score", None),
                "quality_score": getattr(signal, "quality_score", None),
                "side": getattr(signal, "side", None),
                "regime": getattr(signal, "regime", None),
            },
        }
        reject = {
            "symbol": getattr(signal, "symbol", ""),
            "strategy_name": getattr(signal, "strategy_name", ""),
            "reason": "Penalty tier D: aggregated gate soft-fails exhausted quality score.",
            "reason_code": "PENALTY_TIER_REJECT",
            "meta": pl,
        }
        return {"ok": False, "reject": reject, "trace": trace}

    if tier == "B":
        trace["execution_action"] = "open_reduced"
        trace["penalty_tier_size_mult"] = max(0.05, min(1.0, tier_b))
        setattr(signal, "penalty_tier_size_mult", trace["penalty_tier_size_mult"])
        setattr(signal, "exploration_quota_tag", False)
    elif tier == "C":
        trace["execution_action"] = "open_exploration"
        trace["penalty_tier_size_mult"] = max(0.05, min(1.0, tier_c))
        setattr(signal, "penalty_tier_size_mult", trace["penalty_tier_size_mult"])
        setattr(signal, "exploration_quota_tag", bool(tag_c))
    else:
        trace["execution_action"] = "open_normal"
        trace["penalty_tier_size_mult"] = 1.0
        setattr(signal, "penalty_tier_size_mult", 1.0)
        setattr(signal, "exploration_quota_tag", False)

    setattr(signal, "entry_decision_trace", trace)
    return {"ok": True, "reject": None, "trace": trace}
