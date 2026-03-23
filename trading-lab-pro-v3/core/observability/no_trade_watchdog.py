"""
No-trade watchdog: TTL relax min signal score + optional exploration size mult (ladder stages).
Triggers: (1) Nh no signals_fired, (2) M h no entry_opened, (3) K h stale candidates (raw>0, signals_fired=0).
Spec: docs/v9/anti_freeze_adaptive_execution.md §7–§8.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core.observability.anti_freeze_metrics import load_anti_freeze_config
from core.observability.runtime_override_store import (
    apply_min_signal_relaxation_pct,
    get_active_relaxed_min_signal_score,
    get_watchdog_last_stage,
    load_store,
)

_ROOT = Path(__file__).resolve().parent.parent.parent
_LOG_PATH = _ROOT / "data" / "decision_log.jsonl"


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        x = ts.strip().replace("Z", "+00:00")
        d = datetime.fromisoformat(x)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except Exception:
        return None


def _tail_jsonl_rows(max_lines: int = 600) -> list[dict[str, Any]]:
    if not _LOG_PATH.exists():
        return []
    try:
        raw = _LOG_PATH.read_text(encoding="utf-8")
    except Exception:
        return []
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    out: list[dict[str, Any]] = []
    for ln in lines[-max_lines:]:
        try:
            out.append(json.loads(ln))
        except Exception:
            continue
    return out


def _latest_reference_min_from_summaries(rows: list[dict]) -> float | None:
    for r in reversed(rows):
        if str(r.get("event") or "") != "cycle_execution_summary":
            continue
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        be = pl.get("bot_edge") if isinstance(pl.get("bot_edge"), dict) else {}
        v = be.get("min_signal_score_mode_default")
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
    return None


def _raw_count(pl: dict[str, Any]) -> int:
    for k in ("raw_candidates_count", "candidate_rows_after_strategy_filter"):
        n = pl.get(k)
        try:
            return int(n) if n is not None else 0
        except (TypeError, ValueError):
            continue
    return 0


def _signals_fired_count(pl: dict[str, Any]) -> int:
    n = pl.get("signals_fired_count")
    try:
        return int(n) if n is not None else 0
    except (TypeError, ValueError):
        return 0


def _stale_candidates_in_window(
    summaries: list[tuple[datetime, dict]],
    *,
    cut: datetime,
) -> bool:
    in_win = [(d, r) for d, r in summaries if d >= cut]
    if not in_win:
        return False
    max_raw = 0
    for _d, r in in_win:
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        max_raw = max(max_raw, _raw_count(pl))
        if _signals_fired_count(pl) > 0:
            return False
    return max_raw > 0


def _default_stage_from_watchdog(wd: dict[str, Any]) -> dict[str, Any]:
    return {
        "relax_min_signal_pct": float(wd.get("relax_min_signal_pct", 8) or 8),
        "override_ttl_minutes": int(wd.get("override_ttl_minutes", 90) or 90),
        "min_relaxed_floor": float(wd.get("min_relaxed_floor", 0.42) or 0.42),
        "exploration_size_mult": wd.get("exploration_size_mult"),
        "exploration_ttl_minutes": wd.get("exploration_ttl_minutes"),
    }


def _normalize_stage_row(row: Any, wd: dict[str, Any]) -> dict[str, Any]:
    base = _default_stage_from_watchdog(wd)
    if not isinstance(row, dict):
        return base
    out = {**base}
    for k in (
        "relax_min_signal_pct",
        "override_ttl_minutes",
        "min_relaxed_floor",
        "exploration_size_mult",
        "exploration_ttl_minutes",
    ):
        if row.get(k) is not None:
            out[k] = row[k]
    return out


def maybe_run_no_trade_watchdog(
    *,
    now: datetime | None = None,
    execution_symbol_count: int | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    cfg = load_anti_freeze_config()
    if not cfg.get("enabled", True):
        return {"skipped": True, "reason": "anti_freeze disabled"}
    if execution_symbol_count is not None and int(execution_symbol_count) <= 0:
        return {"skipped": True, "reason": "no_execution_symbols"}
    wd = cfg.get("no_trade_watchdog") or {}
    if not wd.get("enabled", True):
        return {"skipped": True, "reason": "watchdog disabled"}

    if get_active_relaxed_min_signal_score() is not None:
        st = load_store()
        return {"skipped": True, "reason": "override_already_active", "store": st}

    rows = _tail_jsonl_rows(800)
    h_sig = float(wd.get("hours_no_signals_fired", 2) or 2)
    h_open = float(wd.get("hours_no_entry_opened", 8) or 8)
    h_stale = float(wd.get("hours_stale_candidates", 4) or 4)
    cut_sig = now - timedelta(hours=h_sig)
    cut_open = now - timedelta(hours=h_open)
    cut_stale = now - timedelta(hours=h_stale)

    summaries: list[tuple[datetime, dict]] = []
    last_open: datetime | None = None
    for r in rows:
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None:
            continue
        ev = str(r.get("event") or "")
        if ev == "cycle_execution_summary":
            summaries.append((dt, r))
        elif ev == "entry_opened":
            if last_open is None or dt > last_open:
                last_open = dt

    if not summaries:
        return {"skipped": True, "reason": "no_cycle_summaries_in_tail"}

    recent = [(d, r) for d, r in summaries if d >= cut_sig]
    if not recent:
        return {"skipped": True, "reason": "no_recent_summaries_in_window"}

    all_zero_fire = True
    for _d, r in recent:
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        if _signals_fired_count(pl) > 0:
            all_zero_fire = False
            break

    no_open_long = last_open is None or last_open < cut_open
    stale_candidates = _stale_candidates_in_window(summaries, cut=cut_stale)

    if not all_zero_fire and not no_open_long and not stale_candidates:
        return {
            "skipped": True,
            "reason": "conditions_not_met",
            "all_zero_fire_recent": all_zero_fire,
            "no_open_long": no_open_long,
            "stale_candidates_window": stale_candidates,
            "recent_summaries_n": len(recent),
        }

    stages_raw = wd.get("stages")
    if isinstance(stages_raw, list) and stages_raw:
        stages = [_normalize_stage_row(s, wd) for s in stages_raw]
    else:
        stages = [_default_stage_from_watchdog(wd)]

    last_stage = get_watchdog_last_stage()
    target_stage_num = min(len(stages), max(1, int(last_stage) + 1))
    stage_cfg = stages[target_stage_num - 1]

    ref_min = _latest_reference_min_from_summaries(rows) or 0.62
    relax_pct = float(stage_cfg.get("relax_min_signal_pct", 8) or 8)
    ttl = int(stage_cfg.get("override_ttl_minutes", 90) or 90)
    floor = float(stage_cfg.get("min_relaxed_floor", 0.42) or 0.42)
    ex_mult = stage_cfg.get("exploration_size_mult")
    ex_ttl = stage_cfg.get("exploration_ttl_minutes")
    exploration_mult: float | None = None
    exploration_ttl: int | None = None
    if ex_mult is not None and ex_ttl is not None:
        try:
            _xm = float(ex_mult)
            _xt = int(ex_ttl)
            if abs(_xm - 1.0) > 1e-6:
                exploration_mult = _xm
                exploration_ttl = _xt
        except (TypeError, ValueError):
            exploration_mult = None
            exploration_ttl = None

    st = apply_min_signal_relaxation_pct(
        ref_min,
        relax_pct=relax_pct,
        floor=floor,
        ttl_minutes=ttl,
        reason="no_trade_watchdog",
        meta={
            "hours_no_signals_fired": h_sig,
            "hours_no_entry_opened": h_open,
            "hours_stale_candidates": h_stale,
            "reference_min": ref_min,
            "watchdog_stage": target_stage_num,
            "trigger": {
                "zero_signals_fired_window": bool(all_zero_fire),
                "no_entry_opened": bool(no_open_long),
                "stale_candidates": bool(stale_candidates),
            },
        },
        exploration_mult=exploration_mult,
        exploration_ttl_minutes=exploration_ttl,
        persistent_updates={"watchdog_last_stage": int(target_stage_num)},
    )

    try:
        from core.observability.decision_log import log_decision

        log_decision(
            "anti_freeze_watchdog",
            {
                "action": "relax_min_signal_score",
                "store": st,
                "watchdog_stage": target_stage_num,
                "trigger": {
                    "all_zero_signals_fired_in_window_h": h_sig,
                    "no_entry_opened_before_h": h_open,
                    "stale_candidates_window_h": h_stale,
                    "fired": {
                        "zero_signals": bool(all_zero_fire),
                        "no_open": bool(no_open_long),
                        "stale": bool(stale_candidates),
                    },
                },
            },
            reason_code="NO_TRADE_WATCHDOG_RELAX",
        )
    except Exception:
        pass

    return {"skipped": False, "applied": True, "store": st, "watchdog_stage": target_stage_num}
