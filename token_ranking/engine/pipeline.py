"""
Run full pipeline: load universe -> filter -> score -> watchlists.
"""
from __future__ import annotations

import json
from pathlib import Path

from engine.binance_universe_loader import load_binance_universe, SymbolInfo
from engine.universe_filter import filter_universe
from engine.opportunity_ranker import score_symbol, OpportunityRow
from engine.watchlist_builder import build_watchlists, WatchlistEntry


def load_config() -> dict:
    p = Path(__file__).resolve().parent.parent / "config" / "opportunity_engine.v1.json"
    if not p.exists():
        return {}
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def run_pipeline(config: dict | None = None) -> tuple[list[OpportunityRow], dict[str, list[WatchlistEntry]]]:
    """
    Returns (all scored rows, watchlists by list_type).
    """
    cfg = config or load_config()
    mode = cfg.get("universe_mode", "futures_only")
    symbols = load_binance_universe(mode)
    filtered = filter_universe(
        symbols,
        allowed_quote_assets=cfg.get("allowed_quote_assets", ["USDT"]),
        exclude_stablecoins=cfg.get("exclude_stablecoins", True),
        exclude_leveraged_tokens=cfg.get("exclude_leveraged_tokens", True),
        min_avg_daily_volume_usd=float(cfg.get("min_avg_daily_volume_usd", 500_000)),
    )
    weights = cfg.get("scoring_weights") or {
        "trendability": 0.35,
        "tradeability": 0.30,
        "setup_readiness": 0.35,
    }
    scored: list[OpportunityRow] = []
    for s in filtered:
        try:
            row = score_symbol(s, weights=weights)
            scored.append(row)
        except Exception:
            continue
    top_n = int(cfg.get("top_n_per_watchlist", 20))
    watchlists = build_watchlists(scored, top_n=top_n)
    return scored, watchlists
