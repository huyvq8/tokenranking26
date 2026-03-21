"""Feature nhẹ từ klines 1h/15m (Tier 2–3) — chỉ cho shortlist."""
from __future__ import annotations

from typing import Any

from core.market_data.client import Kline1h


def build_features_from_klines(
    klines_1h: list[Kline1h],
    klines_15m: list[Kline1h] | None = None,
) -> dict[str, Any]:
    if not klines_1h:
        return {}
    ks = list(klines_1h)
    closes = [k.close for k in ks]
    last = closes[-1]
    window = ks[-24:] if len(ks) >= 24 else ks
    lo_w = min(k.low for k in window)
    hi_w = max(k.high for k in window)
    rng = (hi_w - lo_w) or 1e-12
    pos_in_range = max(0.0, min(1.0, (last - lo_w) / rng))

    tail = ks[-14:] if len(ks) >= 14 else ks
    ranges = [k.high - k.low for k in tail]
    atr_proxy = sum(ranges) / len(ranges) if ranges else 0.0
    atr_pct = (atr_proxy / last) if last else 0.0

    n_sma = min(20, len(closes))
    sma = sum(closes[-n_sma:]) / n_sma if n_sma else last
    slope_simple = (closes[-1] - closes[-6]) / closes[-6] if len(closes) >= 6 and closes[-6] else 0.0

    k0 = ks[-1]
    body = abs(k0.close - k0.open) or 1e-12
    lower_wick = min(k0.open, k0.close) - k0.low
    upper_wick = k0.high - max(k0.open, k0.close)
    wick_ratio_lower = max(0.0, lower_wick / body)
    wick_ratio_upper = max(0.0, upper_wick / body)

    # compression: std of ranges last 12 bars / mean range
    w12 = ks[-12:] if len(ks) >= 12 else ks
    r12 = [k.high - k.low for k in w12]
    mean_r = sum(r12) / len(r12) if r12 else 1e-12
    var = sum((x - mean_r) ** 2 for x in r12) / len(r12) if r12 else 0.0
    std_r = var**0.5
    compression_ratio = std_r / mean_r if mean_r else 1.0

    out: dict[str, Any] = {
        "close_last": last,
        "pos_in_range_24h": pos_in_range,
        "atr_proxy": atr_proxy,
        "atr_pct": atr_pct,
        "sma20": sma,
        "slope_6bar_pct": slope_simple,
        "wick_ratio_lower": wick_ratio_lower,
        "wick_ratio_upper": wick_ratio_upper,
        "compression_ratio": compression_ratio,
        "bars_1h": len(ks),
    }

    if klines_15m and len(klines_15m) >= 8:
        k15 = list(klines_15m)[-24:]
        r15 = [k.high - k.low for k in k15]
        m15 = sum(r15) / len(r15) if r15 else 1e-12
        out["range_mean_15m"] = m15
        out["bars_15m"] = len(k15)
    return out
