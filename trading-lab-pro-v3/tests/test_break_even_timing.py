"""BE only when R + hold gates pass."""
from __future__ import annotations

from types import SimpleNamespace

from core.profit.exit_policy import evaluate_exit_policy_move_sl


def _pos(**kw: object) -> SimpleNamespace:
    return SimpleNamespace(**kw)


def test_no_be_when_hold_too_short() -> None:
    cfg = {
        "enabled": True,
        "by_strategy": {
            "trend_following": {
                "be_enabled": True,
                "be_trigger_r": 0.5,
                "be_offset_r": 0.0,
                "lock_profit_enabled": False,
                "min_hold_seconds_before_be": 10_000,
            }
        },
    }
    p = _pos(
        strategy_name="trend_following",
        side="long",
        entry_price=100.0,
        stop_loss=98.0,
        initial_stop_loss=98.0,
    )
    # ur = (101-100)/(100-98)=0.5R, hold 100s < 10000
    r = evaluate_exit_policy_move_sl(p, 101.0, hold_seconds=100.0, regime="balanced", cfg=cfg)
    assert r is None


def test_be_when_gates_pass() -> None:
    cfg = {
        "enabled": True,
        "by_strategy": {
            "trend_following": {
                "be_enabled": True,
                "be_trigger_r": 0.5,
                "be_offset_r": 0.0,
                "lock_profit_enabled": False,
                "min_hold_seconds_before_be": 0,
            }
        },
    }
    p = _pos(
        strategy_name="trend_following",
        side="long",
        entry_price=100.0,
        stop_loss=98.0,
        initial_stop_loss=98.0,
    )
    r = evaluate_exit_policy_move_sl(p, 101.0, hold_seconds=100.0, regime="balanced", cfg=cfg)
    assert r is not None
    assert r.move_sl_reason == "break_even"
    assert abs(r.suggested_sl - 100.0) < 1e-6
