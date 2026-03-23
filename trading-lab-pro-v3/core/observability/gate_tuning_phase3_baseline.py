"""
Baseline snapshot thật trước apply Phase 3.
Spec: docs/v9/gate_tuning_phase_3_baseline_and_override.md §3–4
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.observability.gate_tuning_phase3_metrics import (
    load_baseline_quality_metrics,
    load_baseline_throughput_metrics,
)


def _utc_iso(now: datetime | None = None) -> str:
    d = now or datetime.now(timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def capture_baseline_snapshot_for_apply(
    proposal: dict[str, Any],
    cfg: dict[str, Any],
    *,
    now_utc: datetime | None = None,
    db_session: Any | None = None,
    portfolio_name: str = "Paper Portfolio",
    log_path: Any = None,
    fast_stop_minutes: float = 15.0,
) -> dict[str, Any]:
    """
    Gộp throughput (decision_log) + quality (DB). proposal hiện chỉ dùng cho note/meta sau này.
    """
    _ = proposal
    now = now_utc or datetime.now(timezone.utc)
    bl = cfg.get("baseline") or {}
    try:
        wh = float(bl.get("baseline_window_hours", 168))
    except (TypeError, ValueError):
        wh = 168.0

    tp = load_baseline_throughput_metrics(wh, now_utc=now, log_path=log_path)
    missing: list[str] = list(tp.get("missing_metrics") or [])

    if db_session is None:
        q = {
            "fast_stopout_rate": None,
            "avg_realized_r": None,
            "avg_pnl_per_trade": None,
            "close_trade_count": 0,
            "missing_metrics": ["db_session_required_for_quality_metrics"],
        }
    else:
        q = load_baseline_quality_metrics(
            db_session,
            portfolio_name=portfolio_name,
            window_hours=wh,
            now_utc=now,
            fast_stop_minutes=fast_stop_minutes,
        )
    missing.extend(q.get("missing_metrics") or [])

    metrics: dict[str, Any] = {
        "raw_candidates_avg": tp.get("raw_candidates_avg"),
        "signals_fired_avg": tp.get("signals_fired_avg"),
        "opened_avg": tp.get("opened_avg"),
        "soft_blocked_avg": tp.get("soft_blocked_avg"),
        "hard_blocked_avg": tp.get("hard_blocked_avg"),
        "fast_stopout_rate": q.get("fast_stopout_rate"),
        "avg_realized_r": q.get("avg_realized_r"),
        "avg_pnl_per_trade": q.get("avg_pnl_per_trade"),
        "close_trade_count": q.get("close_trade_count"),
    }

    seen: set[str] = set()
    missing_dedup = []
    for m in missing:
        if m not in seen:
            seen.add(m)
            missing_dedup.append(m)

    return {
        "captured_at": _utc_iso(now),
        "baseline_window_hours": wh,
        "portfolio": portfolio_name,
        "metrics": metrics,
        "missing_metrics": missing_dedup,
        "note": None,
    }
