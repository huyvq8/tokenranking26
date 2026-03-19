"""
Filter Binance universe by tradability and minimum market quality.
"""
from __future__ import annotations

import time

from engine.binance_universe_loader import SymbolInfo

# Stablecoins to exclude (base asset)
STABLECOINS = frozenset({"USDC", "USDT", "BUSD", "DAI", "TUSD", "USDP", "FDUSD", "PYUSD"})
# Leveraged tokens pattern
LEVERAGED_SUFFIXES = ("BULL", "BEAR", "UP", "DOWN")


def _is_leveraged(base: str) -> bool:
    base = (base or "").upper()
    if base in LEVERAGED_SUFFIXES:
        return True
    if base.endswith("BULL") or base.endswith("BEAR"):
        return True
    return False


def _is_ascii_base(base: str) -> bool:
    """Exclude symbols with non-ASCII base (display/API safety)."""
    try:
        (base or "").encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def filter_universe(
    symbols: list[SymbolInfo],
    *,
    allowed_quote_assets: list[str] | None = None,
    exclude_stablecoins: bool = True,
    exclude_leveraged_tokens: bool = True,
    min_avg_daily_volume_usd: float = 500_000,
    min_listing_days: int = 0,
) -> list[SymbolInfo]:
    """
    Return only symbols that pass filters.
    min_listing_days: if > 0, require onboard_date_ms and age >= days (futures onboardDate).
    """
    allowed_quote_assets = allowed_quote_assets or ["USDT"]
    now_ms = int(time.time() * 1000)
    min_age_ms = int(min_listing_days) * 86400 * 1000 if min_listing_days and min_listing_days > 0 else 0
    out: list[SymbolInfo] = []
    for s in symbols:
        if s.quote_asset not in allowed_quote_assets:
            continue
        if exclude_stablecoins and s.base_asset in STABLECOINS:
            continue
        if exclude_leveraged_tokens and _is_leveraged(s.base_asset):
            continue
        if not _is_ascii_base(s.base_asset):
            continue
        if s.quote_volume_24h < min_avg_daily_volume_usd:
            continue
        if min_age_ms > 0 and s.onboard_date_ms is not None:
            if now_ms - int(s.onboard_date_ms) < min_age_ms:
                continue
        out.append(s)
    return out
