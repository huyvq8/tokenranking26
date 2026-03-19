"""
Fetch Binance Futures klines and persist (incremental-friendly).
"""
from __future__ import annotations

import time
from typing import Any

import httpx

BINANCE_FUTURES_KLINES = "https://fapi.binance.com/fapi/v1/klines"
BINANCE_PREMIUM_INDEX = "https://fapi.binance.com/fapi/v1/premiumIndex"


def fetch_klines(
    symbol: str,
    interval: str = "1h",
    limit: int = 500,
    start_time_ms: int | None = None,
) -> list[tuple[int, float, float, float, float, float]]:
    """Return list of (open_time_ms, o, h, l, c, v)."""
    params: dict[str, Any] = {"symbol": symbol, "interval": interval, "limit": min(limit, 1500)}
    if start_time_ms is not None:
        params["startTime"] = start_time_ms
    try:
        with httpx.Client(timeout=20) as client:
            r = client.get(BINANCE_FUTURES_KLINES, params=params)
            r.raise_for_status()
            arr = r.json()
    except Exception:
        return []
    out: list[tuple[int, float, float, float, float, float]] = []
    for k in arr:
        if len(k) >= 6:
            out.append(
                (
                    int(k[0]),
                    float(k[1]),
                    float(k[2]),
                    float(k[3]),
                    float(k[4]),
                    float(k[5]),
                )
            )
    return out


def fetch_all_funding_rates() -> dict[str, float]:
    """symbol -> lastFundingRate (Futures premium index batch)."""
    out: dict[str, float] = {}
    try:
        with httpx.Client(timeout=30) as client:
            r = client.get(BINANCE_PREMIUM_INDEX)
            r.raise_for_status()
            arr = r.json()
    except Exception:
        return out
    if isinstance(arr, dict):
        arr = [arr]
    for item in arr:
        sym = item.get("symbol", "")
        try:
            fr = float(item.get("lastFundingRate", 0) or 0)
            if sym:
                out[sym] = fr
        except (TypeError, ValueError):
            continue
    return out


def sleep_rate_limit(seconds: float = 0.05) -> None:
    time.sleep(seconds)
