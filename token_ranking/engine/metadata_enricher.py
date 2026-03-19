"""
Optional CMC enrichment (spec §6). Engine runs without CMC.
"""
from __future__ import annotations

import os
from typing import Any

import httpx

CMC_QUOTES_URL = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest"


def enrich_symbols_cmc(symbols_base: list[str]) -> dict[str, dict[str, Any]]:
    """
    symbol (base e.g. BTC) -> {market_cap, tags_hint, name}
    """
    key = (os.environ.get("CMC_API_KEY") or "").strip()
    if not key or not symbols_base:
        return {}
    # CMC allows comma-separated symbols (limited batch)
    out: dict[str, dict[str, Any]] = {}
    chunk = 50
    for i in range(0, len(symbols_base), chunk):
        part = symbols_base[i : i + chunk]
        try:
            with httpx.Client(timeout=20) as client:
                r = client.get(
                    CMC_QUOTES_URL,
                    params={"symbol": ",".join(part), "convert": "USD"},
                    headers={"X-CMC_PRO_API_KEY": key},
                )
                r.raise_for_status()
                data = r.json().get("data") or {}
        except Exception:
            continue
        for sym, row in data.items():
            if not isinstance(row, dict):
                continue
            usd = (row.get("quote") or {}).get("USD") or {}
            out[sym.upper()] = {
                "market_cap": float(usd.get("market_cap") or 0),
                "name": row.get("name"),
                "cmc_rank": row.get("cmc_rank"),
            }
    return out


def event_penalty_from_enrichment(_symbol: str, _enrich: dict | None) -> float:
    """Placeholder for event risk (listings, unlocks). Extend when data available."""
    return 0.0
