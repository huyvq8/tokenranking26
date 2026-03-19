"""
Setup Readiness Score: whether the token is near an actionable setup now.
Simplified: regime alignment + strength of move (momentum or mean-reversion setup).
"""
from __future__ import annotations

from engine.binance_universe_loader import SymbolInfo
from engine.regime_profiler import derive_regime


def score_setup_readiness(s: SymbolInfo) -> float:
    """
    Readiness: high when regime is clear and move is in a "setup zone".
    - high_momentum + positive change => breakout/long setup
    - risk_off + negative change => short / mean-reversion long later
    - balanced => lower readiness
    """
    chg = s.price_change_percent_24h
    vol = s.quote_volume_24h
    regime = derive_regime(chg, vol)
    if regime == "high_momentum":
        # Strong momentum = near breakout continuation
        strength = min(chg / 12.0, 1.0)
        vol_confirm = min(vol / 30_000_000, 1.0)
        return 0.3 + 0.4 * max(0, strength) + 0.3 * vol_confirm
    if regime == "risk_off":
        # Clear downtrend = short or mean-reversion setup
        strength = min(abs(chg) / 12.0, 1.0)
        return 0.3 + 0.5 * strength
    # Balanced: some readiness if there's a small edge
    return 0.1 + 0.15 * min(abs(chg) / 5.0, 1.0)
