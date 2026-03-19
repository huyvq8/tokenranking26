"""
Historical behavior fingerprint from OHLCV (spec §8.5) — simplified deterministic metrics.
"""
from __future__ import annotations

from typing import Any


def _ohlcv(c: Any) -> tuple[float, float, float, float]:
    if isinstance(c, dict):
        return float(c["open"]), float(c["high"]), float(c["low"]), float(c["close"])
    return float(c.open), float(c.high), float(c.low), float(c.close)


def profile_behavior(candles: list, lookback: int = 50) -> dict[str, Any]:
    """
    Compute proxies: directional persistence, false breakout proxy, wick instability,
    mean reversion speed proxy, pump continuation proxy.
    """
    if not candles or len(candles) < 5:
        return {
            "breakout_follow_through_proxy": None,
            "false_breakout_proxy": None,
            "directional_persistence": None,
            "wick_body_instability": None,
            "mean_reversion_speed_proxy": None,
            "post_pump_continuation_proxy": None,
            "post_pump_exhaustion_proxy": None,
        }
    use = candles[-lookback:] if len(candles) > lookback else candles
    # Directional persistence: consecutive same-direction closes
    pers = 0
    best_run = 0
    last_dir = 0
    for i in range(1, len(use)):
        o1, _, _, c1 = _ohlcv(use[i - 1])
        o2, _, _, c2 = _ohlcv(use[i])
        d = 1 if c2 > c1 else (-1 if c2 < c1 else 0)
        if d == 0:
            continue
        if d == last_dir:
            pers += 1
            best_run = max(best_run, pers)
        else:
            pers = 1
            last_dir = d
    directional_persistence = min(best_run / max(len(use) - 1, 1), 1.0)

    # Wick/body instability (avg upper+lower wick / body)
    wick_scores = []
    for c in use[-20:]:
        o, h, lo, cl = _ohlcv(c)
        body = abs(cl - o) or 1e-12
        uw = h - max(o, cl)
        lw = min(o, cl) - lo
        wick_scores.append((uw + lw) / body)
    wick_body_instability = sum(wick_scores) / len(wick_scores) if wick_scores else None

    # False breakout proxy: large wick opposite to body direction
    false_breaks = 0
    for c in use[-20:]:
        o, h, lo, cl = _ohlcv(c)
        body = cl - o
        if body > 0 and (h - max(o, cl)) > abs(body) * 1.5:
            false_breaks += 1
        elif body < 0 and (min(o, cl) - lo) > abs(body) * 1.5:
            false_breaks += 1
    false_breakout_proxy = false_breaks / min(20, len(use))

    # Mean reversion: after |move| > 2% next bar reversal rate
    rev = 0
    big = 0
    for i in range(1, len(use)):
        o, h, lo, cl = _ohlcv(use[i - 1])
        o2, _, _, c2 = _ohlcv(use[i])
        if o and abs(cl - o) / o * 100 >= 2.0:
            big += 1
            if (cl > o and c2 < o2) or (cl < o and c2 > o2):
                rev += 1
    mean_reversion_speed_proxy = (rev / big) if big else None

    # Large green run then red = exhaustion proxy
    pump_bars = sum(1 for c in use[-10:] if _ohlcv(c)[3] > _ohlcv(c)[0])
    post_pump_exhaustion_proxy = max(0, (pump_bars / 10) - 0.5) if len(use) >= 10 else None
    post_pump_continuation_proxy = min(pump_bars / 10, 1.0) if len(use) >= 10 else None

    # Follow-through: body in trend direction / range
    follow = 0
    n = 0
    for i in range(1, len(use)):
        _, h1, l1, c1 = _ohlcv(use[i - 1])
        o2, h2, l2, c2 = _ohlcv(use[i])
        rng = h1 - l1 or 1e-12
        if c1 > o2:  # bias up
            follow += max(0, (c2 - o2) / rng)
        elif c1 < o2:
            follow += max(0, (o2 - c2) / rng)
        n += 1
    breakout_follow_through_proxy = (follow / n) if n else None

    return {
        "breakout_follow_through_proxy": breakout_follow_through_proxy,
        "false_breakout_proxy": false_breakout_proxy,
        "directional_persistence": directional_persistence,
        "wick_body_instability": wick_body_instability,
        "mean_reversion_speed_proxy": mean_reversion_speed_proxy,
        "post_pump_continuation_proxy": post_pump_continuation_proxy,
        "post_pump_exhaustion_proxy": post_pump_exhaustion_proxy,
    }
