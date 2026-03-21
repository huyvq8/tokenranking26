"""Manual overrides JSON + merge layer → danh sách execution (Phase 1)."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from core.universe.eligibility import is_eligible_volume, quote_volume_usd
from core.universe.paths import MANUAL_WATCHLIST_OVERRIDES_PATH
from core.universe.pre_rank import pre_rank_bases
from core.watchlist import get_watchlist

logger = logging.getLogger(__name__)

VALID_MODES = frozenset({"always_include", "prefer_include", "normal"})


@dataclass(frozen=True)
class ManualEntry:
    symbol: str
    mode: str


def _normalize_mode(raw: str) -> str:
    m = (raw or "normal").strip().lower()
    return m if m in VALID_MODES else "normal"


def load_manual_entries() -> list[ManualEntry]:
    if not MANUAL_WATCHLIST_OVERRIDES_PATH.exists():
        return [ManualEntry(s, "always_include") for s in get_watchlist()]
    try:
        data = json.loads(MANUAL_WATCHLIST_OVERRIDES_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("manual_watchlist_overrides.json invalid: %s — fallback legacy watchlist.txt", e)
        return [ManualEntry(s, "always_include") for s in get_watchlist()]
    entries_raw = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries_raw, list):
        return [ManualEntry(s, "always_include") for s in get_watchlist()]
    out: list[ManualEntry] = []
    for item in entries_raw:
        if not isinstance(item, dict):
            continue
        sym = str(item.get("symbol", "")).strip().upper()
        if not sym:
            continue
        out.append(ManualEntry(sym, _normalize_mode(str(item.get("mode", "normal")))))
    return out if out else [ManualEntry(s, "always_include") for s in get_watchlist()]


def save_manual_entries(entries: list[ManualEntry]) -> None:
    MANUAL_WATCHLIST_OVERRIDES_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "entries": [{"symbol": e.symbol, "mode": e.mode} for e in entries],
    }
    tmp = MANUAL_WATCHLIST_OVERRIDES_PATH.with_suffix(MANUAL_WATCHLIST_OVERRIDES_PATH.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(MANUAL_WATCHLIST_OVERRIDES_PATH)


def save_manual_symbols_as_entries(symbols: list[str], default_mode: str = "always_include") -> None:
    mode = _normalize_mode(default_mode)
    if mode == "prefer_include":
        mode = "always_include"
    save_manual_entries([ManualEntry(s.strip().upper(), mode) for s in symbols if s.strip()])


def get_manual_symbols_for_ui() -> list[str]:
    return [e.symbol for e in load_manual_entries()]


def merge_execution_symbols(
    cfg: dict[str, Any],
    perpetual_bases: set[str],
    ticker_by_base: dict[str, dict[str, Any]],
    manual_entries: list[ManualEntry],
    dynamic_ranked: list[str] | None = None,
) -> tuple[list[str], list[str], list[str], list[dict[str, Any]]]:
    """
    Returns:
      execution_symbols, manual_resolved, dynamic_ranked, details (per execution row)

    ``dynamic_ranked``: nếu None → Tier-1 pre-rank volume (+ boost |%%| move).
    """
    min_vol = float(cfg.get("min_volume_24h_usd") or 0)
    deny = list(cfg.get("symbol_denylist") or [])
    max_pre = int(cfg.get("max_pre_rank_symbols") or 50)
    max_exec = max(1, int(cfg.get("max_execution_watchlist") or 20))
    always_if_eligible = bool(cfg.get("manual_watchlist_always_include_if_eligible", True))

    if dynamic_ranked is None:
        dynamic_ranked = pre_rank_bases(
            ticker_by_base,
            min_vol,
            deny,
            max_pre,
            use_abs_move_boost=bool(cfg.get("pre_rank_use_abs_move_boost", True)),
        )
    dynamic_set = set(dynamic_ranked)

    eligible_vol_bases = {
        b
        for b in ticker_by_base
        if is_eligible_volume(b, ticker_by_base, min_vol, deny)
    }

    execution: list[str] = []
    details_by_symbol: dict[str, dict[str, Any]] = {}

    def _add(sym: str, source: str, codes: list[str], pinned: bool) -> None:
        if sym in details_by_symbol:
            prev = details_by_symbol[sym]
            src = prev.get("source", "")
            if source not in src:
                prev["source"] = f"{src}+{source}" if src else source
            prev["reason_codes"] = sorted(set(prev.get("reason_codes", []) + codes))
            prev["pinned"] = prev.get("pinned", False) or pinned
            return
        if len(execution) >= max_exec:
            return
        row = ticker_by_base.get(sym, {})
        details_by_symbol[sym] = {
            "symbol": sym,
            "source": source,
            "pinned": pinned,
            "reason_codes": list(codes),
            "quote_volume_24h": quote_volume_usd(row) if row else 0.0,
            "last_price": float(row.get("lastPrice", 0) or 0) if row else 0.0,
            "price_change_percent_24h": float(row.get("priceChangePercent", 0) or 0) if row else 0.0,
        }
        execution.append(sym)

    for e in manual_entries:
        if e.mode != "always_include":
            continue
        s = e.symbol
        if s not in perpetual_bases:
            continue
        if always_if_eligible and s not in eligible_vol_bases:
            continue
        _add(s, "manual", ["always_include"], True)

    for s in dynamic_ranked:
        if s in details_by_symbol:
            prev = details_by_symbol[s]
            codes = list(prev.get("reason_codes", []))
            if "dynamic_pre_rank" not in codes:
                prev["reason_codes"] = sorted(set(codes + ["dynamic_pre_rank"]))
            if prev.get("source") == "manual":
                prev["source"] = "both"
            continue
        _add(s, "dynamic", ["dynamic_pre_rank"], False)

    for e in manual_entries:
        if e.mode != "prefer_include":
            continue
        s = e.symbol
        if s not in perpetual_bases or s in details_by_symbol:
            continue
        if s not in dynamic_set and s not in eligible_vol_bases:
            continue
        src = "both" if s in dynamic_set else "manual"
        _add(s, src, ["prefer_include"] + (["dynamic_pre_rank"] if s in dynamic_set else []), True)

    for e in manual_entries:
        if e.mode != "normal":
            continue
        s = e.symbol
        if s not in perpetual_bases or s in details_by_symbol:
            continue
        if s not in eligible_vol_bases:
            continue
        _add(s, "manual", ["normal_eligible"], False)

    execution = execution[:max_exec]
    manual_resolved = [e.symbol for e in manual_entries if e.symbol in perpetual_bases]
    detail_list = [details_by_symbol[s] for s in execution if s in details_by_symbol]
    return execution, manual_resolved, dynamic_ranked, detail_list
