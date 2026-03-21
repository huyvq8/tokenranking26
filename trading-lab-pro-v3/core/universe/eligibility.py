"""Lọc theo volume tối thiểu + denylist (sau khi đã giới hạn PERPETUAL USDT)."""
from __future__ import annotations

from typing import Any


def quote_volume_usd(row: dict[str, Any]) -> float:
    try:
        return float(row.get("quoteVolume") or 0)
    except (TypeError, ValueError):
        return 0.0


def is_eligible_volume(
    base: str,
    ticker_by_base: dict[str, dict[str, Any]],
    min_volume_24h_usd: float,
    symbol_denylist: list[str],
) -> bool:
    b = base.strip().upper()
    deny = {str(x).strip().upper() for x in (symbol_denylist or []) if str(x).strip()}
    if b in deny:
        return False
    row = ticker_by_base.get(b)
    if not row:
        return False
    return quote_volume_usd(row) >= float(min_volume_24h_usd or 0)
