"""Pre-brain sizing chain log + tradability guard."""
from __future__ import annotations

from core.risk.sizing_reject_diagnosis import (
    build_pre_brain_sizing_chain_log,
    largest_pre_brain_compressor_from_chain,
    pre_brain_tradability_guard_check,
)


def test_build_pre_brain_chain_and_largest_compressor():
    ch = build_pre_brain_sizing_chain_log(
        post_risk_engine_usd=100.0,
        after_volatility_guard_usd=100.0,
        confidence_mult=0.5,
        regime_score=0.5,
        strategy_weight=1.0,
        portfolio_heat_mult=1.0,
        entry_combo_mult=1.0,
        after_dynamic_usd=25.0,
        after_combo_usd=25.0,
        pre_brain_v4_usd=25.0,
        effective_min_trade_usd=12.0,
    )
    assert ch["post_risk_engine_usd"] == 100.0
    assert ch["after_confidence_mult_usd"] == 50.0
    assert ch["after_regime_score_usd"] == 25.0
    assert ch["pre_brain_v4_usd"] == 25.0
    assert ch["pre_brain_total_shrink_ratio"] == 0.25
    assert ch["largest_pre_brain_compressor"] == "confidence_mult"
    name, r = largest_pre_brain_compressor_from_chain(
        post_risk_engine_usd=100.0,
        after_volatility_guard_usd=100.0,
        after_confidence_usd=50.0,
        after_regime_usd=25.0,
        after_strategy_weight_usd=25.0,
        after_portfolio_heat_usd=25.0,
        pre_brain_v4_usd=25.0,
        entry_combo_mult=1.0,
    )
    assert name == "confidence_mult"
    assert r == 0.5


def test_guard_disabled_passes():
    chain = build_pre_brain_sizing_chain_log(
        post_risk_engine_usd=30.0,
        after_volatility_guard_usd=30.0,
        confidence_mult=0.1,
        regime_score=0.1,
        strategy_weight=1.0,
        portfolio_heat_mult=1.0,
        entry_combo_mult=1.0,
        after_dynamic_usd=0.3,
        after_combo_usd=0.3,
        pre_brain_v4_usd=0.3,
        effective_min_trade_usd=12.0,
    )
    r = pre_brain_tradability_guard_check(
        post_risk_engine_usd=30.0,
        pre_brain_v4_usd=0.3,
        eff_min_trade_usd=12.0,
        sizing_cfg={},
        pre_brain_chain=chain,
    )
    assert r["ok"] is True


def test_guard_floor_reject():
    chain = build_pre_brain_sizing_chain_log(
        post_risk_engine_usd=40.0,
        after_volatility_guard_usd=40.0,
        confidence_mult=0.2,
        regime_score=0.2,
        strategy_weight=1.0,
        portfolio_heat_mult=1.0,
        entry_combo_mult=1.0,
        after_dynamic_usd=1.6,
        after_combo_usd=1.6,
        pre_brain_v4_usd=1.6,
        effective_min_trade_usd=12.0,
    )
    r = pre_brain_tradability_guard_check(
        post_risk_engine_usd=40.0,
        pre_brain_v4_usd=1.6,
        eff_min_trade_usd=12.0,
        sizing_cfg={
            "pre_brain_tradability_guard": {
                "enabled": True,
                "pre_brain_min_shrink_ratio": 0.05,
                "pre_brain_min_trade_floor_when_risk_valid": 12,
            }
        },
        pre_brain_chain=chain,
    )
    assert r["ok"] is False
    assert r["trigger"] == "below_min_trade_floor"


def test_guard_shrink_ratio_reject():
    chain = build_pre_brain_sizing_chain_log(
        post_risk_engine_usd=40.0,
        after_volatility_guard_usd=40.0,
        confidence_mult=0.5,
        regime_score=0.5,
        strategy_weight=1.0,
        portfolio_heat_mult=1.0,
        entry_combo_mult=1.0,
        after_dynamic_usd=10.0,
        after_combo_usd=10.0,
        pre_brain_v4_usd=10.0,
        effective_min_trade_usd=5.0,
    )
    r = pre_brain_tradability_guard_check(
        post_risk_engine_usd=40.0,
        pre_brain_v4_usd=10.0,
        eff_min_trade_usd=5.0,
        sizing_cfg={
            "pre_brain_tradability_guard": {
                "enabled": True,
                "pre_brain_min_shrink_ratio": 0.35,
                "pre_brain_min_trade_floor_when_risk_valid": 8,
            }
        },
        pre_brain_chain=chain,
    )
    assert r["ok"] is False
    assert r["trigger"] == "below_min_shrink_ratio"
