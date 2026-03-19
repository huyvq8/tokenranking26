"""
Compute final opportunity score and attach recommended strategy / regime.
"""
from __future__ import annotations

from dataclasses import dataclass

from engine.binance_universe_loader import SymbolInfo
from engine.regime_profiler import derive_regime
from engine.trendability_scorer import score_trendability
from engine.tradeability_scorer import score_tradeability
from engine.setup_readiness_scorer import score_setup_readiness


@dataclass
class OpportunityRow:
    symbol: str
    base_asset: str
    market_type: str
    trendability_score: float
    tradeability_score: float
    setup_readiness_score: float
    final_score: float
    recommended_strategy: str
    regime: str
    price: float
    change_24h: float
    volume_24h: float


def _recommended_strategy(regime: str, change_24h: float) -> str:
    if regime == "high_momentum" and change_24h > 0:
        return "trend_long"
    if regime == "high_momentum" and change_24h > 5:
        return "breakout"
    if regime == "risk_off":
        return "short"
    if regime == "balanced" and change_24h < -3:
        return "pullback"
    if regime == "balanced":
        return "range"
    return "trend_long"


def score_symbol(
    s: SymbolInfo,
    weights: dict[str, float] | None = None,
) -> OpportunityRow:
    w = weights or {"trendability": 0.35, "tradeability": 0.30, "setup_readiness": 0.35}
    tr = score_trendability(s)
    tb = score_tradeability(s)
    sr = score_setup_readiness(s)
    final = w["trendability"] * tr + w["tradeability"] * tb + w["setup_readiness"] * sr
    regime = derive_regime(s.price_change_percent_24h, s.quote_volume_24h)
    rec = _recommended_strategy(regime, s.price_change_percent_24h)
    return OpportunityRow(
        symbol=s.symbol,
        base_asset=s.base_asset,
        market_type=s.market_type,
        trendability_score=round(tr, 4),
        tradeability_score=round(tb, 4),
        setup_readiness_score=round(sr, 4),
        final_score=round(final, 4),
        recommended_strategy=rec,
        regime=regime,
        price=s.last_price,
        change_24h=s.price_change_percent_24h,
        volume_24h=s.quote_volume_24h,
    )
