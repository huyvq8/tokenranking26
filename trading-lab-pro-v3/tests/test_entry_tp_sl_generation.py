"""Entry TP/SL distances: MR tighter than trend; caps respected."""
from __future__ import annotations

from core.profit.exit_policy import compute_tp_sl_distances
from core.strategies.base import StrategySignal
from core.profit.exit_policy import apply_exit_policy_to_signal_at_entry


def test_mr_tp_narrower_than_trend_same_atr() -> None:
    atr = 1.0
    entry = 100.0
    mr = {
        "tp_mode": "atr_or_pct_cap",
        "tp_atr_mult": 1.0,
        "tp_pct_cap": 2.0,
        "sl_atr_mult": 1.0,
        "min_sl_pct": 0.8,
        "max_sl_pct": 2.0,
    }
    tr = {
        "tp_mode": "atr_or_pct_cap",
        "tp_atr_mult": 1.6,
        "tp_pct_cap": 4.0,
        "sl_atr_mult": 1.2,
        "min_sl_pct": 1.0,
        "max_sl_pct": 3.5,
    }
    _, tp_mr, _ = compute_tp_sl_distances(entry=entry, side="long", atr=atr, policy=mr)
    _, tp_tr, _ = compute_tp_sl_distances(entry=entry, side="long", atr=atr, policy=tr)
    assert tp_mr < tp_tr


def test_breakout_respects_tp_pct_cap() -> None:
    atr = 50.0
    entry = 100.0
    pol = {
        "tp_mode": "atr_or_pct_cap",
        "tp_atr_mult": 5.0,
        "tp_pct_cap": 3.0,
        "sl_atr_mult": 1.0,
        "min_sl_pct": 0.9,
        "max_sl_pct": 3.0,
    }
    _, tp_dist, meta = compute_tp_sl_distances(entry=entry, side="long", atr=atr, policy=pol)
    cap = entry * 0.03
    assert tp_dist <= cap + 1e-6
    assert meta.get("tp_cap_dist") is not None


def test_apply_exit_policy_sets_snapshot() -> None:
    cfg = {
        "enabled": True,
        "by_strategy": {
            "mean_reversion": {
                "tp_mode": "atr_or_pct_cap",
                "tp_atr_mult": 1.0,
                "tp_pct_cap": 2.0,
                "sl_atr_mult": 1.0,
                "min_sl_pct": 0.8,
                "max_sl_pct": 2.0,
                "be_enabled": True,
                "be_trigger_r": 0.6,
                "lock_profit_trigger_r": 0.9,
                "lock_profit_keep_r": 0.25,
                "min_hold_seconds_before_be": 0,
                "min_hold_seconds_before_lock": 0,
            }
        },
    }
    sig = StrategySignal(
        "X",
        "mean_reversion",
        "long",
        0.7,
        100.0,
        98.0,
        104.0,
        "t",
        "balanced",
    )
    snap = apply_exit_policy_to_signal_at_entry(sig, regime="balanced", atr=1.0, cfg=cfg)
    assert snap is not None
    assert "tp_pct_at_entry" in snap
    assert getattr(sig, "_exit_policy_snapshot", None) is not None
