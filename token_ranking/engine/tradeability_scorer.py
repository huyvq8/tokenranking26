"""
Tradeability Score: how easy the token is to trade (liquidity, volatility suitability).
Simplified: liquidity from volume, volatility from |change_24h| (not too wild).
"""
from __future__ import annotations

from engine.binance_universe_loader import SymbolInfo


def score_tradeability(s: SymbolInfo) -> float:
    """
    Liquidity score (volume) + volatility quality (not extreme).
    """
    vol = s.quote_volume_24h
    chg = s.price_change_percent_24h
    # Liquidity: more volume = better (cap at 100M)
    liquidity = min(vol / 100_000_000, 1.0)
    # Volatility quality: moderate move is tradeable; extreme = penalty
    abs_chg = abs(chg)
    if abs_chg <= 10:
        vol_quality = 1.0
    elif abs_chg <= 20:
        vol_quality = 0.8
    elif abs_chg <= 40:
        vol_quality = 0.5
    else:
        vol_quality = 0.2
    return 0.6 * liquidity + 0.4 * vol_quality
