"""
Trendability Score: probability that the token can form and sustain a clean directional move.
Simplified: use 24h change strength, volume confirmation, and (optional) kline body ratio.
"""
from __future__ import annotations

from engine.binance_universe_loader import SymbolInfo
from engine.regime_profiler import derive_regime


def score_trendability(s: SymbolInfo) -> float:
    """
    Trendability from 24h move strength and volume.
    Higher when: strong directional move + high volume (confirmation).
    """
    chg = s.price_change_percent_24h
    vol = s.quote_volume_24h
    regime = derive_regime(chg, vol)
    # Strong trend with confirmation
    if regime == "high_momentum":
        strength = min(abs(chg) / 15.0, 1.0)  # cap at 15%
        vol_score = min(vol / 50_000_000, 1.0)  # 50M+ = full
        return 0.4 + 0.4 * strength + 0.2 * vol_score
    if regime == "risk_off":
        # Downtrend is also "trendable" for shorts
        strength = min(abs(chg) / 15.0, 1.0)
        return 0.3 + 0.4 * strength
    # Balanced: weak trendability
    strength = min(abs(chg) / 5.0, 1.0) * 0.5
    return 0.1 + 0.2 * strength
