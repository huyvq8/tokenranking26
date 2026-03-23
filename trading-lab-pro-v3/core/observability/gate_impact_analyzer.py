"""
Metrics từ decision_log cho gate tuning: block share, flow health, stale pressure.
Spec: docs/v9/auto_gate_tuning_and_essential_dashboard.md §4–5 (Phase 1: không shadow linkage).
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from core.observability.anti_freeze_metrics import stale_candidate_freeze_warning
from core.observability.gate_penalty_coverage import collect_gate_codes_seen, iter_decision_rows
from core.observability.gate_tuning_registry import is_never_auto_tune, tunable_gate_codes


def _parse_ts(s: str | None) -> datetime | None:
    if not s or not isinstance(s, str):
        return None
    try:
        x = s.strip().replace("Z", "+00:00")
        d = datetime.fromisoformat(x)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except Exception:
        return None


def cycle_summary_rows_for_stale(rows: list[dict[str, Any]], *, hours: float = 4.0) -> list[dict[str, Any]]:
    """Chuyển rows decision_log → format stale_candidate_freeze_warning."""
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=hours)
    out: list[dict[str, Any]] = []
    for r in rows:
        if str(r.get("event") or "") != "cycle_execution_summary":
            continue
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None or dt < since:
            continue
        out.append(
            {
                "event": "cycle_execution_summary",
                "ts": r.get("ts"),
                "payload": r.get("payload") if isinstance(r.get("payload"), dict) else {},
            }
        )
    return out


def latest_flow_snapshot(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Lấy cycle_execution_summary mới nhất (payload)."""
    for r in reversed(rows):
        if str(r.get("event") or "") != "cycle_execution_summary":
            continue
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        af = pl.get("anti_freeze") if isinstance(pl.get("anti_freeze"), dict) else {}
        be = pl.get("bot_edge") if isinstance(pl.get("bot_edge"), dict) else {}
        return {
            "ts": r.get("ts"),
            "raw_candidates_count": pl.get("raw_candidates_count"),
            "signals_fired_count": pl.get("signals_fired_count"),
            "opened_count": pl.get("opened_count"),
            "soft_blocked_count": af.get("soft_blocked_count"),
            "hard_blocked_count": af.get("hard_blocked_count"),
            "freeze_hint_high_raw_high_hard": af.get("freeze_hint_high_raw_high_hard"),
            "execution_band": be.get("execution_band"),
        }
    return {}


def analyze_gate_impact(
    *,
    hours: float = 24.0,
    log_path: Any = None,
    rows: list[dict[str, Any]] | None = None,
    tunable_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=max(1.0, hours))
    rows = rows if rows is not None else iter_decision_rows(log_path)
    seen = collect_gate_codes_seen(rows, since=since)
    tunable = tunable_gate_codes(tunable_cfg)

    filtered: Counter[str] = Counter()
    for code, n in seen.items():
        if code not in tunable or is_never_auto_tune(code):
            continue
        filtered[code] += n

    total = sum(filtered.values())
    stale_rows = cycle_summary_rows_for_stale(rows, hours=4.0)
    stale_w = stale_candidate_freeze_warning(stale_rows, hours=4.0, now=now)
    stale_pressure = 1.0 if stale_w.get("active") else 0.0

    per_gate: list[dict[str, Any]] = []
    for code, cnt in filtered.most_common(200):
        share = cnt / total if total else 0.0
        per_gate.append(
            {
                "gate_code": code,
                "count_24h_or_window": cnt,
                "block_share": round(share, 4),
            }
        )

    return {
        "window_hours": hours,
        "since_utc": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tunable_gate_events_total": total,
        "stale_candidate_warning_4h_active": bool(stale_w.get("active")),
        "stale_candidate_detail": stale_w,
        "latest_flow": latest_flow_snapshot(rows),
        "gates": per_gate,
    }
