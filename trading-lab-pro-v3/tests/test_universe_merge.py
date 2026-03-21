"""Merge + eligibility (không gọi Binance)."""
from __future__ import annotations

from core.universe.watchlist_manager import ManualEntry, merge_execution_symbols


def _row(vol: float) -> dict:
    return {
        "symbol": "",
        "quoteVolume": str(vol),
        "lastPrice": "1",
        "priceChangePercent": "0",
    }


def test_merge_always_include_then_dynamic():
    perpetual = {"BTC", "ETH", "SOL", "XRP"}
    ticker_by = {
        "BTC": _row(20_000_000),
        "ETH": _row(25_000_000),
        "SOL": _row(18_000_000),
        "XRP": _row(30_000_000),
    }
    cfg = {
        "min_volume_24h_usd": 15_000_000,
        "symbol_denylist": [],
        "max_pre_rank_symbols": 10,
        "max_execution_watchlist": 3,
        "manual_watchlist_always_include_if_eligible": True,
    }
    manual = [ManualEntry("BTC", "always_include")]
    exec_syms, _, dyn, _ = merge_execution_symbols(cfg, perpetual, ticker_by, manual)
    assert "BTC" in exec_syms
    assert exec_syms[0] == "BTC"
    assert len(exec_syms) <= 3
    assert "XRP" in dyn


def test_denylist_filters_dynamic():
    perpetual = {"AAA", "BBB"}
    ticker_by = {"AAA": _row(50_000_000), "BBB": _row(60_000_000)}
    cfg = {
        "min_volume_24h_usd": 1_000_000,
        "symbol_denylist": ["AAA"],
        "max_pre_rank_symbols": 5,
        "max_execution_watchlist": 5,
        "manual_watchlist_always_include_if_eligible": True,
    }
    exec_syms, _, _, _ = merge_execution_symbols(cfg, perpetual, ticker_by, [])
    assert "AAA" not in exec_syms
    assert "BBB" in exec_syms
