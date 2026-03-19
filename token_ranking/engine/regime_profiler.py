"""
Regime: coarse (for strategies) + detailed (uptrend, squeeze, expansion, panic, ...).
"""
from __future__ import annotations

import statistics
from typing import Any


def derive_regime(change_24h: float, volume_24h: float) -> str:
    """Regime from 24h quote. Matches strategy expectations."""
    if change_24h > 5 and volume_24h > 5_000_000:
        return "high_momentum"
    if change_24h < -5:
        return "risk_off"
    return "balanced"


def _ohlcv(c: Any) -> tuple[float, float, float, float]:
    if isinstance(c, dict):
        return float(c["open"]), float(c["high"]), float(c["low"]), float(c["close"])
    return float(c.open), float(c.high), float(c.low), float(c.close)


def _atr_simple(candles: list, period: int = 14) -> float | None:
    if len(candles) < 2:
        return None
    trs = []
    prev_c = None
    for c in candles:
        o, h, lo, cl = _ohlcv(c)
        if prev_c is None:
            trs.append(h - lo)
        else:
            trs.append(max(h - lo, abs(h - prev_c), abs(lo - prev_c)))
        prev_c = cl
    if len(trs) < period:
        return sum(trs) / len(trs) if trs else None
    return sum(trs[-period:]) / period


def profile_regime_detail(
    candles: list | None,
    change_24h: float,
    volume_24h: float,
    atr_pct: float | None,
) -> str:
    """
    Detailed regime using 24h + optional klines + ATR%.
    Values: uptrend, downtrend, range, squeeze, expansion, panic, high_volatility, balanced_mixed
    """
    coarse = derive_regime(change_24h, volume_24h)
    if abs(change_24h) > 25 or (atr_pct is not None and atr_pct > 12):
        return "panic" if change_24h < -15 else "high_volatility"
    if not candles or len(candles) < 20:
        if coarse == "high_momentum":
            return "uptrend" if change_24h > 0 else "expansion"
        if coarse == "risk_off":
            return "downtrend"
        return "balanced_mixed"

    recent = candles[-20:]
    closes = [_ohlcv(c)[3] for c in recent]
    highs = [_ohlcv(c)[1] for c in recent]
    lows = [_ohlcv(c)[2] for c in recent]
    rng = max(highs) - min(lows) or 1e-12
    last_close = closes[-1]
    atr = _atr_simple(candles[-50:], 14) if len(candles) >= 15 else None
    atr_over_range = (atr / rng) if atr else None

    # Squeeze: narrow range vs ATR
    if atr_over_range is not None and atr_over_range < 0.25 and abs(change_24h) < 4:
        return "squeeze"
    # Expansion
    if atr_over_range is not None and atr_over_range > 0.6 and volume_24h > 20_000_000:
        return "expansion"

    ret_20 = (last_close - closes[0]) / (abs(closes[0]) or 1e-12) * 100
    if ret_20 > 3:
        return "uptrend"
    if ret_20 < -3:
        return "downtrend"
    if statistics.pstdev(closes) / (abs(statistics.mean(closes)) or 1e-12) * 100 < 1.5:
        return "range"
    return "balanced_mixed"


def regime_detailed_legacy(change_24h: float, volume_24h: float) -> str:
    """Backward-compatible coarse detail from 24h only."""
    return profile_regime_detail(None, change_24h, volume_24h, None)
