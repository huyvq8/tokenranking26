"""
Build ranked watchlists by strategy type per token_opportunity_ranking_engine.md §10.
"""
from __future__ import annotations

from dataclasses import dataclass

from engine.opportunity_ranker import OpportunityRow

LIST_TYPES = (
    "trend_long",
    "breakout",
    "pullback",
    "short",
    "low_risk",
    "high_liquidity",
)


@dataclass
class WatchlistEntry:
    list_type: str
    rank: int
    symbol: str
    base_asset: str
    score: float
    strategy: str
    regime: str
    change_24h: float
    volume_24h: float
    price: float
    token_type: str = ""
    shortability: str = "allowed"
    hedge_policy: str = "restricted"
    regime_detail: str = ""


def _select_for_list(rows: list[OpportunityRow], list_type: str) -> list[OpportunityRow]:
    if list_type == "trend_long":
        return [r for r in rows if r.regime == "high_momentum" and r.change_24h > 0]
    if list_type == "breakout":
        return [r for r in rows if r.regime == "high_momentum" and r.change_24h > 5]
    if list_type == "pullback":
        # Meme: breakout follow only — skip mean-reversion-style pullback list
        return [
            r
            for r in rows
            if r.regime == "balanced" and -6 < r.change_24h < -2 and r.token_type != "meme"
        ]
    if list_type == "short":
        return [
            r
            for r in rows
            if r.regime == "risk_off" and r.change_24h < -3 and r.shortability != "disabled"
        ]
    if list_type == "low_risk":
        return [r for r in rows if abs(r.change_24h) < 4 and r.tradeability_score > 0.5]
    if list_type == "high_liquidity":
        return sorted(rows, key=lambda x: x.volume_24h, reverse=True)
    return []


def build_watchlists(
    scored: list[OpportunityRow],
    top_n: int = 20,
) -> dict[str, list[WatchlistEntry]]:
    """
    Produce multiple ranked lists: trend_long, breakout, pullback, short, low_risk, high_liquidity.
    """
    result: dict[str, list[WatchlistEntry]] = {}
    for list_type in LIST_TYPES:
        if list_type == "high_liquidity":
            selected = _select_for_list(scored, list_type)[:top_n]
        else:
            selected = sorted(
                _select_for_list(scored, list_type),
                key=lambda x: x.final_score,
                reverse=True,
            )[:top_n]
        result[list_type] = [
            WatchlistEntry(
                list_type=list_type,
                rank=i + 1,
                symbol=r.symbol,
                base_asset=r.base_asset,
                score=r.final_score,
                strategy=r.recommended_strategy,
                regime=r.regime,
                change_24h=r.change_24h,
                volume_24h=r.volume_24h,
                price=r.price,
                token_type=r.token_type,
                shortability=r.shortability,
                hedge_policy=r.hedge_policy,
                regime_detail=r.regime_detail,
            )
            for i, r in enumerate(selected)
        ]
    return result
