"""
Replay-style validation: synthetic decision_log fixtures (before vs after policy/funnel behavior).

Proves (on fixed samples): opens increase, reject mix shifts, hard-safety codes do not explode.
"""
from __future__ import annotations

from pathlib import Path

from core.observability.execution_funnel_report import build_execution_funnel_report

_FIX = Path(__file__).resolve().parent / "fixtures" / "replay"
_NOW = 4_000_000_000.0  # far future unix — includes fixture ts


def _reason_counts(path: Path) -> dict[str, int]:
    rep = build_execution_funnel_report(decision_log_path=path, window_hours=24.0 * 365, now_ts=_NOW)
    return {x["reason_code"]: x["count"] for x in rep.get("top_entry_reject_reasons", [])}


def _stage_counts(path: Path) -> dict[str, int]:
    rep = build_execution_funnel_report(decision_log_path=path, window_hours=24.0 * 365, now_ts=_NOW)
    return {x["blocking_stage"]: x["count"] for x in rep.get("top_entry_reject_by_blocking_stage", [])}


def test_replay_after_vs_before_opens_and_safety():
    b = _FIX / "execution_policy_before.jsonl"
    a = _FIX / "execution_policy_after.jsonl"
    rb = build_execution_funnel_report(decision_log_path=b, window_hours=24.0 * 365, now_ts=_NOW)
    ra = build_execution_funnel_report(decision_log_path=a, window_hours=24.0 * 365, now_ts=_NOW)
    assert int(rb["funnel_sums"]["sum_opened_count"]) == 2
    assert int(ra["funnel_sums"]["sum_opened_count"]) == 8
    assert int(ra["kpi_snapshot"]["soft_open_count"]) >= 1

    rc_b = _reason_counts(b)
    rc_a = _reason_counts(a)
    assert rc_b.get("ENTRY_WEAK_BODY", 0) >= rc_a.get("ENTRY_WEAK_BODY", 0)

    st_b = _stage_counts(b)
    st_a = _stage_counts(a)
    assert "ENTRY_TIMING_OR_FILTER" in st_b and "ENTRY_TIMING_OR_FILTER" in st_a

    risk_b = rc_b.get("RISK_REJECTED", 0)
    risk_a = rc_a.get("RISK_REJECTED", 0)
    assert risk_a <= risk_b + 2, "hard safety reject bucket should not explode in synthetic after sample"
