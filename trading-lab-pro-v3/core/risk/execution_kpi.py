"""
Execution path KPIs at entry — persisted on Trade (open + copied to close) for outcome analytics.

Lives under core.risk (not core.execution) to avoid import cycles:
metrics → trade_r_metrics → this module must not load core.execution.__init__.
"""
from __future__ import annotations

import json
from typing import Any

from core.portfolio.models import Trade
from core.strategies.base import StrategySignal


def execution_kpi_dict_from_signal(signal: StrategySignal) -> dict[str, Any]:
    return {
        "execution_priority_tier": getattr(signal, "_execution_priority_tier", None) or "normal",
        "entry_timing_pass_tier": getattr(signal, "_entry_timing_pass_tier", None) or "strict",
        "cooldown_policy_bypass": bool(getattr(signal, "_entry_cooldown_policy_bypass", False)),
        "tradability_rescue_applied": bool(getattr(signal, "_tradability_rescue_applied", False)),
    }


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
    "parse_execution_kpi_json",
]
