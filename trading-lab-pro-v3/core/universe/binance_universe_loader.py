"""Một request bulk ticker 24h + exchangeInfo (cache TTL) — không N-request/symbol cho discovery."""
from __future__ import annotations

import logging
from typing import Any

from core.market_data.client import (
    fetch_binance_futures_24hr_tickers_bulk_raw,
    fetch_binance_futures_exchange_info_raw,
    _symbol_from_binance,
)
from core.universe.cache import universe_cache

logger = logging.getLogger(__name__)


def fetch_futures_exchange_info(ttl_seconds: float) -> dict[str, Any]:
    cached = universe_cache.get_exchange_info(ttl_seconds)
    if cached is not None:
        return cached
    data = fetch_binance_futures_exchange_info_raw()
    universe_cache.set_exchange_info(data, ttl_seconds)
    return data


def perpetual_usdt_base_symbols(exchange_info: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    symbols = exchange_info.get("symbols") or []
    if not isinstance(symbols, list):
        return out
    for s in symbols:
        if not isinstance(s, dict):
            continue
        if (s.get("status") or "").upper() != "TRADING":
            continue
        if (s.get("quoteAsset") or "").upper() != "USDT":
            continue
        if (s.get("contractType") or "").upper() != "PERPETUAL":
            continue
        sym = s.get("symbol") or ""
        if isinstance(sym, str) and sym.endswith("USDT"):
            out.add(_symbol_from_binance(sym))
    return out


def fetch_futures_24hr_tickers_bulk(ttl_seconds: float) -> list[dict[str, Any]]:
    cached = universe_cache.get_ticker_bulk(ttl_seconds)
    if cached is not None:
        return cached
    data = fetch_binance_futures_24hr_tickers_bulk_raw()
    if not isinstance(data, list):
        logger.warning("ticker/24hr bulk: expected list, got %s", type(data).__name__)
        data = []
    universe_cache.set_ticker_bulk(data, ttl_seconds)
    return data


def index_tickers_by_base(
    rows: list[dict[str, Any]],
    perpetual_bases: set[str],
) -> dict[str, dict[str, Any]]:
    """Chỉ giữ symbol PERPETUAL USDT đã biết từ exchangeInfo."""
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        bsym = row.get("symbol")
        if not isinstance(bsym, str) or not bsym.endswith("USDT"):
            continue
        base = _symbol_from_binance(bsym)
        if base not in perpetual_bases:
            continue
        out[base] = row
    return out
