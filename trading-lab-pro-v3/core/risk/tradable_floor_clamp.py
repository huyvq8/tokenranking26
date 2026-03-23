"""Clamp notional up to effective min trade when pre–brain sizing was already viable."""
from __future__ import annotations

from typing import Any


def apply_tradable_floor_clamp_when_viable(
    final_size_usd: float,
    *,
    pre_brain_v4_usd: float,
    eff_min_trade_usd: float,
    available_cash: float,
    post_risk_engine_usd: float,
    sizing_cfg: dict[str, Any] | None,
    signal_score: float | None,
    required_min_signal_score: float | None,
) -> tuple[float, dict[str, Any]]:
    """
    If dynamic+combo sizing already reached ``eff_min_trade_usd`` but policy/bot-edge/penalty
    chain dropped below, optionally lift back to the floor (capped by cash and risk ceiling).

    Config: ``profit_cfg["sizing"]["tradable_floor_clamp_when_viable"]``::

        enabled: bool (default False)
        require_signal_at_or_above_bot_edge_min: bool (default True)
        cap_clamp_at_pre_brain_v4_usd: bool (default True)
    """
    raw = (sizing_cfg or {}).get("tradable_floor_clamp_when_viable") or {}
    if not bool(raw.get("enabled", False)):
        return float(final_size_usd), {}

    eff = float(eff_min_trade_usd)
    pre = float(pre_brain_v4_usd)
    cur = float(final_size_usd)
    if pre + 1e-9 < eff:
        return cur, {"clamp_skipped": "pre_brain_below_effective_min"}
    if cur + 1e-9 >= eff:
        return cur, {}

    if bool(raw.get("require_signal_at_or_above_bot_edge_min", True)):
        if signal_score is None or required_min_signal_score is None:
            return cur, {"clamp_skipped": "missing_signal_or_required_score"}
        if float(signal_score) + 1e-9 < float(required_min_signal_score):
            return cur, {"clamp_skipped": "signal_below_bot_edge_min"}

    cap_pre = bool(raw.get("cap_clamp_at_pre_brain_v4_usd", True))
    target = eff
    if cap_pre:
        target = min(target, pre)
    target = max(cur, target)
    risk_ceiling = max(0.0, float(post_risk_engine_usd))
    cash = max(0.0, float(available_cash))
    target = min(target, risk_ceiling, cash)
    target = round(target, 2)

    if target + 1e-9 < eff:
        return cur, {
            "clamp_skipped": "cannot_reach_floor_within_cash_or_risk_ceiling",
            "floor_usd": round(eff, 4),
            "max_reachable_usd": target,
        }
    if target > cur + 1e-9:
        return target, {
            "clamp_applied": True,
            "from_usd": round(cur, 4),
            "to_usd": target,
            "pre_brain_v4_usd": round(pre, 4),
            "eff_min_trade_usd": round(eff, 4),
        }
    return cur, {}
