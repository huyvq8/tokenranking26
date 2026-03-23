"""Tradable floor clamp when pre–brain sizing was already viable."""
from __future__ import annotations

from core.risk.tradable_floor_clamp import apply_tradable_floor_clamp_when_viable


def test_clamp_disabled_noop():
    out, meta = apply_tradable_floor_clamp_when_viable(
        2.5,
        pre_brain_v4_usd=30.0,
        eff_min_trade_usd=12.0,
        available_cash=500.0,
        post_risk_engine_usd=40.0,
        sizing_cfg={},
        signal_score=0.6,
        required_min_signal_score=0.55,
    )
    assert out == 2.5
    assert meta == {}


def test_clamp_raises_to_floor_when_enabled():
    sc = {
        "tradable_floor_clamp_when_viable": {
            "enabled": True,
            "require_signal_at_or_above_bot_edge_min": True,
            "cap_clamp_at_pre_brain_v4_usd": True,
        }
    }
    out, meta = apply_tradable_floor_clamp_when_viable(
        2.5,
        pre_brain_v4_usd=30.0,
        eff_min_trade_usd=12.0,
        available_cash=500.0,
        post_risk_engine_usd=40.0,
        sizing_cfg=sc,
        signal_score=0.6,
        required_min_signal_score=0.55,
    )
    assert out == 12.0
    assert meta.get("clamp_applied") is True


def test_clamp_skips_when_signal_below_min():
    sc = {
        "tradable_floor_clamp_when_viable": {
            "enabled": True,
            "require_signal_at_or_above_bot_edge_min": True,
        }
    }
    out, meta = apply_tradable_floor_clamp_when_viable(
        2.5,
        pre_brain_v4_usd=30.0,
        eff_min_trade_usd=12.0,
        available_cash=500.0,
        post_risk_engine_usd=40.0,
        sizing_cfg=sc,
        signal_score=0.5,
        required_min_signal_score=0.55,
    )
    assert out == 2.5
    assert meta.get("clamp_skipped") == "signal_below_bot_edge_min"
