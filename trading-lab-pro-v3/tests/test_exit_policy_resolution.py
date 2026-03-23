"""exit_policy: resolve by strategy + regime overrides."""
from __future__ import annotations

from core.profit.exit_policy import (
    load_exit_policy_config,
    normalize_strategy_key,
    resolve_exit_policy_for_trade,
)


def test_normalize_strategy_short_prefix_maps_to_breakout() -> None:
    assert normalize_strategy_key("short_liquidity") == "breakout_momentum"


def test_resolve_base_mean_reversion() -> None:
    cfg = load_exit_policy_config()
    if not (cfg.get("by_strategy") or {}).get("mean_reversion"):
        return
    p = resolve_exit_policy_for_trade("mean_reversion", "balanced", cfg)
    assert float(p.get("tp_pct_cap", 0)) > 0


def test_regime_override_high_momentum_trend() -> None:
    cfg = load_exit_policy_config()
    ro = (cfg.get("regime_overrides") or {}).get("high_momentum") or {}
    if not ro.get("trend_following"):
        return
    base = resolve_exit_policy_for_trade("trend_following", "balanced", cfg)
    hm = resolve_exit_policy_for_trade("trend_following", "high_momentum", cfg)
    assert float(hm.get("tp_pct_cap", 0)) >= float(base.get("tp_pct_cap", 0))
