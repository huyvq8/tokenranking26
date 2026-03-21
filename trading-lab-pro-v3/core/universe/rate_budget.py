"""Theo dõi áp lực request + degrade độ sâu deep-scan (Phase 3)."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from core.universe.paths import UNIVERSE_RATE_STATE_PATH

logger = logging.getLogger(__name__)


@dataclass
class RateState:
    degrade_level: int  # 0 normal, 1 conservative, 2 protection
    consecutive_heavy_refreshes: int

    @classmethod
    def default(cls) -> "RateState":
        return cls(degrade_level=0, consecutive_heavy_refreshes=0)


def load_rate_state() -> RateState:
    if not UNIVERSE_RATE_STATE_PATH.exists():
        return RateState.default()
    try:
        raw = json.loads(UNIVERSE_RATE_STATE_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return RateState.default()
        return RateState(
            degrade_level=max(0, min(2, int(raw.get("degrade_level", 0)))),
            consecutive_heavy_refreshes=max(0, int(raw.get("consecutive_heavy_refreshes", 0))),
        )
    except Exception:
        return RateState.default()


def save_rate_state(state: RateState) -> None:
    UNIVERSE_RATE_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = UNIVERSE_RATE_STATE_PATH.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(
            {
                "version": 1,
                "degrade_level": state.degrade_level,
                "consecutive_heavy_refreshes": state.consecutive_heavy_refreshes,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    tmp.replace(UNIVERSE_RATE_STATE_PATH)


def deep_scan_cap(cfg: dict[str, Any], state: RateState) -> tuple[int, int, bool]:
    """
    Returns:
      max_1h_symbols, max_15m_symbols, skip_15m entirely
    """
    if not bool(cfg.get("rate_budget_degrade_enabled", True)):
        base = int(cfg.get("max_deep_scan_symbols") or 24)
        b15 = int(cfg.get("max_deep_scan_symbols_breakout_15m") or 12)
        return base, b15, False

    base = max(0, int(cfg.get("max_deep_scan_symbols") or 24))
    b15 = max(0, int(cfg.get("max_deep_scan_symbols_breakout_15m") or 12))
    soft = max(base, int(cfg.get("max_klines_per_refresh_soft_cap") or 40))

    if state.degrade_level >= 1:
        base = max(0, base // 2)
        b15 = max(0, b15 // 2)
    skip_15m = False
    if state.degrade_level >= 2:
        base = 0
        b15 = 0
        skip_15m = True

    base = min(base, soft)
    b15 = min(b15, soft) if not skip_15m else 0
    return base, b15, skip_15m


def update_rate_state_after_refresh(
    cfg: dict[str, Any],
    prev: RateState,
    *,
    klines_fetched: int,
    had_429: bool,
    kline_fail_fraction: float,
) -> RateState:
    """Sau mỗi lần refresh: tăng/giảm degrade theo áp lực."""
    if not bool(cfg.get("rate_budget_degrade_enabled", True)):
        return RateState.default()

    soft = max(1, int(cfg.get("max_klines_per_refresh_soft_cap") or 40))
    nxt = RateState(degrade_level=prev.degrade_level, consecutive_heavy_refreshes=prev.consecutive_heavy_refreshes)

    heavy = had_429 or kline_fail_fraction >= 0.35 or klines_fetched >= soft
    if heavy:
        nxt.consecutive_heavy_refreshes += 1
    else:
        nxt.consecutive_heavy_refreshes = max(0, nxt.consecutive_heavy_refreshes - 1)

    if had_429 or kline_fail_fraction >= 0.5:
        nxt.degrade_level = min(2, nxt.degrade_level + 1)
    elif nxt.consecutive_heavy_refreshes >= 3:
        nxt.degrade_level = min(2, nxt.degrade_level + 1)
    elif not heavy and nxt.consecutive_heavy_refreshes == 0 and nxt.degrade_level > 0:
        nxt.degrade_level -= 1

    if nxt.degrade_level != prev.degrade_level:
        logger.info("universe rate_budget: degrade_level %s -> %s", prev.degrade_level, nxt.degrade_level)
    save_rate_state(nxt)
    return nxt
