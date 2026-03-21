"""Đọc config/universe.active.json — mặc định enabled=false để không đổi hành vi cũ."""
from __future__ import annotations

import json
from typing import Any

from core.universe.paths import UNIVERSE_CONFIG_PATH

_DEFAULT: dict[str, Any] = {
    "version": 1,
    "enabled": False,
    "quote_asset": "USDT",
    "perpetual_only": True,
    "min_volume_24h_usd": 15_000_000,
    "refresh_seconds": 180,
    "ticker_bulk_ttl_seconds": 120,
    "exchange_info_ttl_seconds": 1800,
    "kline_1h_ttl_seconds": 120,
    "kline_15m_ttl_seconds": 60,
    "max_pre_rank_symbols": 50,
    "max_deep_scan_symbols": 24,
    "max_deep_scan_symbols_breakout_15m": 12,
    "max_execution_watchlist": 20,
    "manual_watchlist_always_include_if_eligible": True,
    "manual_watchlist_modes_enabled": True,
    "dynamic_shortlist_enabled": True,
    "pre_rank_use_abs_move_boost": True,
    "sticky_hold_refreshes": 3,
    "entry_rank_threshold": 10,
    "exit_rank_threshold": 15,
    "max_snapshot_age_warn_seconds": 600,
    "rate_budget_degrade_enabled": True,
    "max_klines_per_refresh_soft_cap": 40,
    "symbol_denylist": [],
    "strategy_score_thresholds": {
        "mean_reversion": 0.45,
        "trend_following": 0.50,
        "breakout_momentum": 0.50,
        "liquidity_sweep_reversal": 0.48,
    },
    "dynamic_shortlist_per_strategy": {
        "mean_reversion": 8,
        "trend_following": 8,
        "breakout_momentum": 8,
        "liquidity_sweep_reversal": 5,
    },
    "diversity_max_per_sector": 4,
    "diversity_enabled": True,
    "acceptance_events_enabled": True,
}


def load_universe_config() -> dict[str, Any]:
    out = dict(_DEFAULT)
    if not UNIVERSE_CONFIG_PATH.exists():
        return out
    try:
        raw = json.loads(UNIVERSE_CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            out.update(raw)
            # merge nested dicts for strategy keys
            for k in ("strategy_score_thresholds", "dynamic_shortlist_per_strategy"):
                if isinstance(raw.get(k), dict) and isinstance(out.get(k), dict):
                    merged = dict(out[k])
                    merged.update(raw[k])
                    out[k] = merged
    except Exception:
        pass
    return out


def universe_engine_enabled() -> bool:
    return bool(load_universe_config().get("enabled", False))
