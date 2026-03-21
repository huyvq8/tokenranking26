"""Sự kiện rollout Universe + rollup 24h/7d (JSONL, nhẹ)."""
from __future__ import annotations

import json
import logging
import time
from collections import Counter
from pathlib import Path
from typing import Any

from core.universe.paths import UNIVERSE_ACCEPTANCE_EVENTS_PATH

logger = logging.getLogger(__name__)

_MAX_BYTES_BEFORE_WARN = 50 * 1024 * 1024


def _append_line(obj: dict[str, Any]) -> None:
    UNIVERSE_ACCEPTANCE_EVENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    try:
        if UNIVERSE_ACCEPTANCE_EVENTS_PATH.exists():
            if UNIVERSE_ACCEPTANCE_EVENTS_PATH.stat().st_size > _MAX_BYTES_BEFORE_WARN:
                logger.warning(
                    "universe_acceptance_events.jsonl > %s MB — nên rotate/xóa thủ công",
                    _MAX_BYTES_BEFORE_WARN // (1024 * 1024),
                )
        with open(UNIVERSE_ACCEPTANCE_EVENTS_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        logger.exception("acceptance append failed")


def append_universe_refresh_event(snap: dict[str, Any]) -> None:
    us = snap.get("universe_summary") or {}
    ht = snap.get("http_telemetry") or {}
    tick = ht.get("binance_tick_window") or {}
    _append_line(
        {
            "kind": "universe_refresh",
            "ts": time.time(),
            "eligible_liquidity_count": us.get("eligible_liquidity_count"),
            "scored_symbols_n": us.get("scored_symbols_n"),
            "execution_symbols_n": len(snap.get("execution_symbols") or []),
            "candidates_passing_any_strategy_n": us.get("dynamic_candidates_passing_any_strategy_n"),
            "degrade_level": us.get("degrade_level"),
            "had_429_tick": bool(tick.get("had_429")),
            "count_429_tick": int(tick.get("count_429") or 0),
            "weight_1m_max_tick": tick.get("weight_1m_max_seen"),
            "single_strategy_mode_active": us.get("single_strategy_mode_active"),
            "runtime_strategy_scope_mode": us.get("runtime_strategy_scope_mode"),
            "dynamic_candidates_filtered_by_scope_count": us.get("dynamic_candidates_filtered_by_scope_count"),
            "degraded": bool(snap.get("degraded")),
        }
    )


def append_cycle_acceptance_event(
    *,
    signals_fired_n: int,
    opened_n: int,
    reject_reasons: dict[str, int],
    universe_snapshot_stale: bool,
    dynamic_entry_opened: list[str],
    universe_v9: bool,
) -> None:
    _append_line(
        {
            "kind": "cycle_tick",
            "ts": time.time(),
            "universe_v9": universe_v9,
            "signals_fired_n": signals_fired_n,
            "opened_n": opened_n,
            "reject_reasons": dict(reject_reasons),
            "universe_snapshot_stale": universe_snapshot_stale,
            "dynamic_entry_opened": list(dynamic_entry_opened),
        }
    )


def _read_recent_events(cutoff_ts: float, max_lines: int = 150_000) -> list[dict[str, Any]]:
    p: Path = UNIVERSE_ACCEPTANCE_EVENTS_PATH
    if not p.exists():
        return []
    try:
        size = p.stat().st_size
        tail_bytes = 8 * 1024 * 1024
        if size > tail_bytes:
            with open(p, "rb") as f:
                f.seek(size - tail_bytes)
                raw = f.read().decode("utf-8", errors="replace")
        else:
            raw = p.read_text(encoding="utf-8")
    except Exception:
        logger.exception("acceptance read failed")
        return []
    out: list[dict[str, Any]] = []
    for line in raw.splitlines()[-max_lines:]:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        if float(obj.get("ts") or 0) >= cutoff_ts:
            out.append(obj)
    return out


def rollup_acceptance_window(*, hours: float) -> dict[str, Any]:
    """Tổng hợp thô cho dashboard (không DB)."""
    cutoff = time.time() - hours * 3600.0
    evs = _read_recent_events(cutoff)
    ur = [e for e in evs if e.get("kind") == "universe_refresh"]
    cy = [e for e in evs if e.get("kind") == "cycle_tick"]

    def _mean(key: str) -> float | None:
        xs = [float(e[key]) for e in ur if e.get(key) is not None]
        return sum(xs) / len(xs) if xs else None

    rej = Counter()
    stale_cycles = 0
    dyn_opens = 0
    sig_total = 0
    open_total = 0
    for e in cy:
        if e.get("universe_snapshot_stale"):
            stale_cycles += 1
        sig_total += int(e.get("signals_fired_n") or 0)
        open_total += int(e.get("opened_n") or 0)
        for s, c in (e.get("reject_reasons") or {}).items():
            try:
                rej[str(s)] += int(c)
            except Exception:
                pass
        dyn_opens += len(e.get("dynamic_entry_opened") or [])

    # degrade_level time: giữa hai universe_refresh liên tiếp
    deg_seconds = {0: 0.0, 1: 0.0, 2: 0.0}
    ur_sorted = sorted(ur, key=lambda x: float(x.get("ts") or 0))
    for i in range(len(ur_sorted) - 1):
        t0 = float(ur_sorted[i].get("ts") or 0)
        t1 = float(ur_sorted[i + 1].get("ts") or 0)
        lvl = int(ur_sorted[i].get("degrade_level") or 0)
        lvl = max(0, min(2, lvl))
        deg_seconds[lvl] += max(0.0, t1 - t0)

    return {
        "window_hours": hours,
        "universe_refresh_n": len(ur),
        "cycle_tick_n": len(cy),
        "mean_eligible_liquidity": _mean("eligible_liquidity_count"),
        "mean_scored_symbols": _mean("scored_symbols_n"),
        "mean_execution_symbols": _mean("execution_symbols_n"),
        "mean_passing_strategy_candidates": _mean("candidates_passing_any_strategy_n"),
        "universe_refresh_with_429_n": sum(1 for e in ur if e.get("had_429_tick")),
        "degrade_level_seconds_approx": deg_seconds,
        "cycle_signals_fired_total": sig_total,
        "cycle_opened_total": open_total,
        "cycle_stale_flag_count": stale_cycles,
        "dynamic_entry_opened_events_n": dyn_opens,
        "top_reject_reasons": dict(rej.most_common(12)),
    }
