"""
Exploration slot quota vs exploitation (anti-freeze production): cap concurrent exploration
positions + optional notional % of equity. Tags come from Position.thesis_metadata_json.exploration_slot.
"""
from __future__ import annotations

import json
from typing import Any

from core.observability.anti_freeze_metrics import load_anti_freeze_config
from core.observability.runtime_override_store import get_exploration_size_mult


def _position_exploration_slot(position: Any) -> bool:
    raw = getattr(position, "thesis_metadata_json", None) or "{}"
    try:
        meta = json.loads(raw) if isinstance(raw, str) else {}
    except Exception:
        meta = {}
    return bool(meta.get("exploration_slot"))


def count_exploration_open_positions(open_positions: list[Any]) -> int:
    return sum(1 for p in open_positions if _position_exploration_slot(p))


def exploration_open_notional_usd(open_positions: list[Any], quotes: dict[str, Any]) -> float:
    total = 0.0
    for p in open_positions:
        if not _position_exploration_slot(p):
            continue
        sym = (getattr(p, "symbol", "") or "").strip().upper()
        q = quotes.get(sym)
        px = float(getattr(q, "price", 0) or 0) if q is not None else 0.0
        if px <= 0:
            px = float(getattr(p, "entry_price", 0) or 0)
        qty = float(getattr(p, "quantity", 0) or 0)
        total += abs(px * qty)
    return round(total, 4)


def exploration_quota_allows_new_entry(
    *,
    signal: Any,
    symbol: str,
    open_positions: list[Any],
    equity_usd: float,
    quotes: dict[str, Any],
    af_cfg: dict[str, Any] | None = None,
) -> tuple[bool, str, str]:
    root = af_cfg if af_cfg is not None else load_anti_freeze_config()
    eq = (root.get("exploration_quota") or {}) if isinstance(root, dict) else {}
    if not eq.get("enabled"):
        return True, "", ""

    tagged = bool(getattr(signal, "exploration_quota_tag", False))
    sym_u = (symbol or "").strip().upper()
    allow = root.get("exploration_symbols_allowlist") or []
    in_allow = not allow or sym_u in {str(x).strip().upper() for x in allow}
    if get_exploration_size_mult() is not None and in_allow:
        tagged = True

    if not tagged:
        return True, "", ""

    max_n = int(eq.get("max_concurrent_exploration_positions", 2) or 2)
    max_n = max(0, max_n)
    cur = count_exploration_open_positions(open_positions)
    if max_n >= 0 and cur >= max_n:
        return (
            False,
            "EXPLORATION_QUOTA_FULL",
            f"concurrent={cur} max={max_n}",
        )

    max_pct = float(eq.get("max_exploration_notional_pct_of_equity", 0) or 0)
    if max_pct > 0 and equity_usd > 0:
        cap = equity_usd * max_pct / 100.0
        notion = exploration_open_notional_usd(open_positions, quotes)
        if notion >= cap:
            return (
                False,
                "EXPLORATION_NOTION_CAP",
                f"notion={notion:.2f} cap={cap:.2f}",
            )

    return True, "", ""
