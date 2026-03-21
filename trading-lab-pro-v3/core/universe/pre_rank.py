"""Xếp hạng sơ bộ: liquidity + (optional) động 24h — Tier 1 cheap scan."""
from __future__ import annotations

from typing import Any

from core.universe.eligibility import is_eligible_volume, quote_volume_usd


def _abs_change_pct(row: dict[str, Any]) -> float:
    try:
        return abs(float(row.get("priceChangePercent", 0) or 0))
    except (TypeError, ValueError):
        return 0.0


def pre_rank_bases(
    ticker_by_base: dict[str, dict[str, Any]],
    min_volume_24h_usd: float,
    symbol_denylist: list[str],
    max_symbols: int,
    *,
    use_abs_move_boost: bool = True,
) -> list[str]:
    eligible: list[tuple[str, float]] = []
    for base in ticker_by_base:
        if not is_eligible_volume(base, ticker_by_base, min_volume_24h_usd, symbol_denylist):
            continue
        row = ticker_by_base[base]
        qv = quote_volume_usd(row)
        if use_abs_move_boost:
            boost = 1.0 + _abs_change_pct(row) / 100.0
            score = qv * boost
        else:
            score = qv
        eligible.append((base, score))
    eligible.sort(key=lambda x: x[1], reverse=True)
    n = max(1, int(max_symbols or 1))
    return [b for b, _ in eligible[:n]]
