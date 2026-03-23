"""Lock-profit: trigger + hold + keep_r."""
from __future__ import annotations

from types import SimpleNamespace

from core.profit.exit_policy import evaluate_exit_policy_move_sl


def _pos(**kw: object) -> SimpleNamespace:
    return SimpleNamespace(**kw)


def test_lock_only_after_hold() -> None:
    cfg = {
        "enabled": True,
        "by_strategy": {
            "mean_reversion": {
                "be_enabled": False,
                "lock_profit_enabled": True,
                "lock_profit_trigger_r": 0.8,
                "lock_profit_keep_r": 0.25,
                "min_hold_seconds_before_lock": 5000,
            }
        },
    }
    p = _pos(
        strategy_name="mean_reversion",
        side="long",
        entry_price=100.0,
        stop_loss=99.0,
        initial_stop_loss=99.0,
    )
    # 1R profit, but hold short
    r = evaluate_exit_policy_move_sl(p, 101.0, hold_seconds=10.0, regime="balanced", cfg=cfg)
    assert r is None


def test_lock_sl_placement_long() -> None:
    cfg = {
        "enabled": True,
        "by_strategy": {
            "mean_reversion": {
                "be_enabled": False,
                "lock_profit_enabled": True,
                "lock_profit_trigger_r": 0.5,
                "lock_profit_keep_r": 0.4,
                "min_hold_seconds_before_lock": 0,
            }
        },
    }
    p = _pos(
        strategy_name="mean_reversion",
        side="long",
        entry_price=100.0,
        stop_loss=99.0,
        initial_stop_loss=99.0,
    )
    r = evaluate_exit_policy_move_sl(p, 101.0, hold_seconds=100.0, regime="balanced", cfg=cfg)
    assert r is not None
    assert r.move_sl_reason == "lock_profit"
    # risk 1.0 -> lock at entry + 0.4
    assert abs(r.suggested_sl - 100.4) < 1e-5
