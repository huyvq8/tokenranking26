"""
Load tradable symbols from Binance (Futures USD-M by default).
Primary universe source per token_opportunity_ranking_engine.md.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

BINANCE_FUTURES_EXCHANGE_INFO = "https://fapi.binance.com/fapi/v1/exchangeInfo"
BINANCE_FUTURES_TICKER_24HR = "https://fapi.binance.com/fapi/v1/ticker/24hr"
BINANCE_SPOT_EXCHANGE_INFO = "https://api.binance.com/api/v3/exchangeInfo"
BINANCE_SPOT_TICKER_24HR = "https://api.binance.com/api/v3/ticker/24hr"


@dataclass
class SymbolInfo:
    symbol: str
    market_type: str
    status: str
    base_asset: str
    quote_asset: str
    is_eligible: bool
    quote_volume_24h: float = 0.0
    price_change_percent_24h: float = 0.0
    last_price: float = 0.0
    onboard_date_ms: int | None = None  # Binance futures: onboardDate


def _symbol_from_binance(s: str) -> str:
    s = (s or "").strip().upper()
    if s.endswith("USDT"):
        return s[:-4]
    if s.endswith("BUSD"):
        return s[:-4]
    return s


def load_futures_universe() -> list[SymbolInfo]:
    """Fetch all USDT perpetual symbols from Binance Futures."""
    result: list[SymbolInfo] = []
    try:
        with httpx.Client(timeout=30) as client:
            r = client.get(BINANCE_FUTURES_EXCHANGE_INFO)
            r.raise_for_status()
            data = r.json()
    except Exception:
        return result
    for sym_info in data.get("symbols", []):
        sym = sym_info.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        if sym_info.get("contractType") != "PERPETUAL":
            continue
        status = sym_info.get("status", "")
        if status != "TRADING":
            continue
        onboard = sym_info.get("onboardDate")
        onboard_ms = int(onboard) if onboard is not None else None
        result.append(
            SymbolInfo(
                symbol=sym,
                market_type="futures",
                status=status,
                base_asset=_symbol_from_binance(sym),
                quote_asset="USDT",
                is_eligible=True,
                onboard_date_ms=onboard_ms,
            )
        )
    return result


def load_spot_universe() -> list[SymbolInfo]:
    """Fetch all USDT symbols from Binance Spot."""
    result: list[SymbolInfo] = []
    try:
        with httpx.Client(timeout=30) as client:
            r = client.get(BINANCE_SPOT_EXCHANGE_INFO)
            r.raise_for_status()
            data = r.json()
    except Exception:
        return result
    for sym_info in data.get("symbols", []):
        sym = sym_info.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        status = sym_info.get("status", "")
        if status != "TRADING":
            continue
        # Spot: some symbols expose listing time in filters or not — optional
        onboard_ms = None
        result.append(
            SymbolInfo(
                symbol=sym,
                market_type="spot",
                status=status,
                base_asset=_symbol_from_binance(sym),
                quote_asset="USDT",
                is_eligible=True,
                onboard_date_ms=onboard_ms,
            )
        )
    return result


def fetch_24h_ticker_futures() -> dict[str, dict]:
    """Fetch 24h ticker for all symbols from Futures. Returns {symbol: {quoteVolume, priceChangePercent, lastPrice}}."""
    out: dict[str, dict] = {}
    try:
        with httpx.Client(timeout=30) as client:
            r = client.get(BINANCE_FUTURES_TICKER_24HR)
            r.raise_for_status()
            arr = r.json()
    except Exception:
        return out
    for item in arr:
        sym = item.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        try:
            out[sym] = {
                "quoteVolume": float(item.get("quoteVolume", 0) or 0),
                "priceChangePercent": float(item.get("priceChangePercent", 0) or 0),
                "lastPrice": float(item.get("lastPrice", 0) or 0),
            }
        except (TypeError, ValueError):
            continue
    return out


def fetch_24h_ticker_spot() -> dict[str, dict]:
    """Fetch 24h ticker for all symbols from Spot."""
    out: dict[str, dict] = {}
    try:
        with httpx.Client(timeout=30) as client:
            r = client.get(BINANCE_SPOT_TICKER_24HR)
            r.raise_for_status()
            arr = r.json()
    except Exception:
        return out
    for item in arr:
        sym = item.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        try:
            out[sym] = {
                "quoteVolume": float(item.get("quoteVolume", 0) or 0),
                "priceChangePercent": float(item.get("priceChangePercent", 0) or 0),
                "lastPrice": float(item.get("lastPrice", 0) or 0),
            }
        except (TypeError, ValueError):
            continue
    return out


def load_binance_universe(mode: str = "futures_only") -> list[SymbolInfo]:
    """
    Load universe and enrich with 24h stats.
    mode: futures_only | spot_only | spot_and_futures
    """
    if mode == "futures_only":
        symbols = load_futures_universe()
        ticker = fetch_24h_ticker_futures()
    elif mode == "spot_only":
        symbols = load_spot_universe()
        ticker = fetch_24h_ticker_spot()
    else:
        symbols = load_futures_universe()
        if not symbols:
            symbols = load_spot_universe()
        ticker = fetch_24h_ticker_futures()
        if not ticker:
            ticker = fetch_24h_ticker_spot()
    for s in symbols:
        t = ticker.get(s.symbol, {})
        s.quote_volume_24h = t.get("quoteVolume", 0) or 0
        s.price_change_percent_24h = t.get("priceChangePercent", 0) or 0
        s.last_price = t.get("lastPrice", 0) or 0
    return symbols
