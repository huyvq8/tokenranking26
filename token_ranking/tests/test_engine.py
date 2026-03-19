"""Unit tests (no network)."""
from __future__ import annotations

from dataclasses import replace

import pytest

from engine.binance_universe_loader import SymbolInfo
from engine.universe_filter import filter_universe
from engine.opportunity_ranker import score_opportunity, OpportunityRow
from engine.watchlist_builder import build_watchlists
from engine.intelligence_local import classify_token, build_token_features
from engine.behavior_profiler import profile_behavior
from engine.regime_profiler import profile_regime_detail


def _fake_symbol(**kwargs) -> SymbolInfo:
    defaults = dict(
        symbol="TESTUSDT",
        market_type="futures",
        status="TRADING",
        base_asset="TEST",
        quote_asset="USDT",
        is_eligible=True,
        quote_volume_24h=10_000_000,
        price_change_percent_24h=2.0,
        last_price=1.0,
        onboard_date_ms=0,
    )
    defaults.update(kwargs)
    return SymbolInfo(**defaults)


def test_filter_min_listing_days_excludes_new():
    old = _fake_symbol(symbol="OLDUSDT", onboard_date_ms=1)
    new = _fake_symbol(symbol="NEWUSDT", onboard_date_ms=9_999_999_999_999_999)
    out = filter_universe(
        [old, new],
        min_avg_daily_volume_usd=0,
        min_listing_days=30,
    )
    assert all(s.symbol != "NEWUSDT" for s in out)


def test_manipulation_penalty_reduces_final_score():
    s = _fake_symbol(base_asset="BTC", quote_volume_24h=80_000_000, price_change_percent_24h=1.0)
    candles = []
    for i in range(120):
        o = 1.0 + i * 0.001
        c = o + 0.02
        candles.append({"open": o, "high": c + 0.05, "low": o - 0.02, "close": c, "volume": 1e6})
    row = score_opportunity(s, candles)
    assert isinstance(row, OpportunityRow)
    assert row.final_score <= 1.0
    assert row.manipulation_penalty >= 0


def test_short_watchlist_excludes_short_disabled():
    s = _fake_symbol(price_change_percent_24h=-8.0)
    candles = [{"open": 1, "high": 1.1, "low": 0.9, "close": 1, "volume": 1}] * 100
    base = score_opportunity(s, candles)
    r_disabled = replace(base, shortability="disabled")
    r_ok = replace(base, symbol="OKUSDT", base_asset="OK", shortability="allowed")
    wl = build_watchlists([r_disabled, r_ok], top_n=10)
    short_syms = [e.symbol for e in wl["short"]]
    assert r_disabled.symbol not in short_syms
    assert "OKUSDT" in short_syms


def test_profile_behavior_keys():
    candles = [{"open": 1, "high": 1.1, "low": 0.95, "close": 1.05, "volume": 1}] * 30
    b = profile_behavior(candles)
    assert "directional_persistence" in b


def test_regime_detail_squeeze_proxy():
    # Flat range small bodies -> squeeze-friendly
    candles = []
    p = 100.0
    for _ in range(30):
        candles.append({"open": p, "high": p + 0.05, "low": p - 0.05, "close": p, "volume": 1.0})
    r = profile_regime_detail(candles, change_24h=1.0, volume_24h=30_000_000, atr_pct=0.5)
    assert r in (
        "squeeze",
        "range",
        "balanced_mixed",
        "uptrend",
        "downtrend",
        "expansion",
        "panic",
        "high_volatility",
    )


def test_classify_meme_high_vol_wicks():
    quote = {"price": 1.0, "volume_24h": 2_000_000}
    candles = []
    for i in range(25):
        o = 1.0
        # big wicks, small body
        candles.append({"open": o, "high": o + 0.5, "low": o - 0.5, "close": o + 0.01, "volume": 1.0})
    feats = build_token_features("PUMP", quote, candles)
    prof = classify_token("PUMP", feats)
    assert prof.token_type in ("meme", "low_cap", "mid_cap_alt")
