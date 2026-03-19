"""
Identify current regime: uptrend, downtrend, range, high_volatility.
Uses 24h change and volume; can be extended with klines later.
"""
from __future__ import annotations


def derive_regime(change_24h: float, volume_24h: float) -> str:
    """Regime from 24h quote. Matches strategy expectations."""
    if change_24h > 5 and volume_24h > 5_000_000:
        return "high_momentum"
    if change_24h < -5:
        return "risk_off"
    return "balanced"


def regime_detailed(change_24h: float, volume_24h: float) -> str:
    """More granular: uptrend, downtrend, range, expansion."""
    if change_24h > 8 and volume_24h > 10_000_000:
        return "uptrend"
    if change_24h < -8:
        return "downtrend"
    if abs(change_24h) <= 2:
        return "range"
    if change_24h > 3:
        return "uptrend"
    return "downtrend"
