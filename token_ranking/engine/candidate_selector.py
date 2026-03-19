"""
Pick top trade candidates across watchlists for execution / export (spec §11 hook).
"""
from __future__ import annotations

from engine.watchlist_builder import WatchlistEntry


def select_candidates(
    watchlists: dict[str, list[WatchlistEntry]],
    max_total: int = 30,
) -> list[dict]:
    """
    Deduplicate by symbol; keep highest score entry and merge source list tags.
    """
    merged: dict[str, dict] = {}
    for list_type, entries in watchlists.items():
        for e in entries:
            key = e.symbol
            if key not in merged:
                merged[key] = {"entry": e, "lists": [list_type]}
            else:
                m = merged[key]
                if list_type not in m["lists"]:
                    m["lists"].append(list_type)
                if float(e.score) > float(m["entry"].score):
                    m["entry"] = e
    items = sorted(merged.values(), key=lambda x: -float(x["entry"].score))
    out = []
    for m in items[:max_total]:
        e = m["entry"]
        out.append(
            {
                "symbol": e.symbol,
                "base_asset": e.base_asset,
                "score": e.score,
                "regime": e.regime,
                "strategy": e.strategy,
                "source_lists": m["lists"],
            }
        )
    return out
