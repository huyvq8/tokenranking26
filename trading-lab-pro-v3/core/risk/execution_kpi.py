"""
Execution path KPIs at entry — persisted on Trade (open + copied to close) for outcome analytics.

Lives under core.risk (not core.execution) to avoid import cycles:
metrics → trade_r_metrics → this module must not load core.execution.__init__.
"""
from __future__ import annotations

import json
from typing import Any

from core.portfolio.models import Position, Trade
from core.strategies.base import StrategySignal


def execution_kpi_dict_from_signal(signal: StrategySignal) -> dict[str, Any]:
    out: dict[str, Any] = {
        "execution_priority_tier": getattr(signal, "_execution_priority_tier", None) or "normal",
        "entry_timing_pass_tier": getattr(signal, "_entry_timing_pass_tier", None) or "strict",
        "cooldown_policy_bypass": bool(getattr(signal, "_entry_cooldown_policy_bypass", False)),
        "tradability_rescue_applied": bool(getattr(signal, "_tradability_rescue_applied", False)),
        "tradability_rescue_variant": getattr(signal, "_tradability_rescue_variant", None),
        "pre_rescue_size_usd": getattr(signal, "_tradability_rescue_pre_size_usd", None),
        "post_rescue_size_usd": getattr(signal, "_tradability_rescue_post_size_usd", None),
        "planned_r_multiple": getattr(signal, "_tradability_rescue_planned_r_multiple", None),
    }
    ep = getattr(signal, "_exit_policy_snapshot", None)
    if isinstance(ep, dict) and ep:
        out["exit_policy"] = ep
    return out


def execution_kpi_json_from_signal(signal: StrategySignal) -> str:
    return json.dumps(execution_kpi_dict_from_signal(signal), sort_keys=True)


def attach_execution_kpi_json_to_open_trade(trade: Trade, signal: StrategySignal) -> None:
    trade.execution_kpi_json = execution_kpi_json_from_signal(signal)


def copy_execution_kpi_open_to_close(close_trade: Trade, open_trade: Trade | None) -> None:
    if open_trade is None:
        return
    raw = getattr(open_trade, "execution_kpi_json", None)
    if raw:
        close_trade.execution_kpi_json = raw


def merge_exit_outcome_into_close_kpi(
    close_trade: Trade,
    *,
    position: Position,
    exit_price: float,
    note: str,
    close_source: str,
) -> None:
    """Augment close row execution_kpi_json with exit_reason_detail + realized_pct (exit_policy observability)."""
    raw = getattr(close_trade, "execution_kpi_json", None)
    if not raw or not str(raw).strip():
        return
    try:
        k = json.loads(raw)
    except Exception:
        return
    if not isinstance(k, dict):
        return
    try:
        from core.profit.exit_policy import exit_reason_detail_from_note
    except Exception:
        return
    k["exit_reason_detail"] = exit_reason_detail_from_note(note, close_source)
    side = (getattr(position, "side", "long") or "long").strip().lower()
    direction = 1 if side == "long" else -1
    epv = float(getattr(position, "entry_price", 0) or 0)
    if epv > 0:
        k["realized_pct_at_close"] = round(
            (float(exit_price) - epv) / epv * 100.0 * direction,
            6,
        )
    try:
        close_trade.execution_kpi_json = json.dumps(k, sort_keys=True)
    except Exception:
        pass


def parse_execution_kpi_json(raw: str | None) -> dict[str, Any] | None:
    if not raw or not str(raw).strip():
        return None
    try:
        out = json.loads(raw)
        return out if isinstance(out, dict) else None
    except Exception:
        return None


__all__ = [
    "attach_execution_kpi_json_to_open_trade",
    "copy_execution_kpi_open_to_close",
    "execution_kpi_dict_from_signal",
    "execution_kpi_json_from_signal",
    "merge_exit_outcome_into_close_kpi",
    "parse_execution_kpi_json",
]
