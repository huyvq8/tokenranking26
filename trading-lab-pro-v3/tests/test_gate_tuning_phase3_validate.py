from core.observability.gate_tuning_lifecycle import (
    APPLIED,
    CONFIRMED_GOOD,
    PROPOSED,
    ROLLED_BACK,
    ops_summary_from_proposals,
    proposal_effective_status,
)
from core.observability.gate_tuning_phase3_validate import (
    can_confirm_good,
    validate_baseline_at_apply,
    validate_conservative_apply_actions,
)


def test_validate_conservative_one_action():
    ok, _ = validate_conservative_apply_actions(["penalty_delta"])
    assert ok
    bad, msg = validate_conservative_apply_actions(["penalty_delta", "threshold_relax"])
    assert not bad and "one" in msg.lower()


def test_validate_conservative_forbidden_combo():
    cfg = {
        "conservative_apply": {
            "one_action_per_apply": False,
            "forbidden_action_combos": [["mode_change", "threshold_change"]],
        }
    }
    ok, _ = validate_conservative_apply_actions(["mode_change", "threshold_change"], cfg)
    assert not ok


def test_validate_baseline():
    cfg = {
        "baseline": {
            "required_metrics": ["raw_candidates_avg", "fast_stopout_rate"],
        }
    }
    ok_none, _ = validate_baseline_at_apply(None, cfg)
    assert not ok_none
    ok, _ = validate_baseline_at_apply(
        {
            "baseline_window_hours": 168,
            "captured_at": "2026-01-01T00:00:00Z",
            "metrics": {"raw_candidates_avg": 1.2, "fast_stopout_rate": 0.1},
        },
        cfg,
    )
    assert ok


def test_validate_baseline_rejects_null_metric():
    cfg = {"baseline": {"required_metrics": ["opened_avg"]}}
    ok, msg = validate_baseline_at_apply(
        {
            "baseline_window_hours": 24,
            "captured_at": "2026-01-01T00:00:00Z",
            "metrics": {"opened_avg": None},
        },
        cfg,
    )
    assert not ok and "null" in msg


def test_validate_baseline_fail_on_missing_signals_when_configured():
    cfg = {"baseline": {"fail_on_non_empty_missing_metrics": True, "required_metrics": ["opened_avg"]}}
    ok, msg = validate_baseline_at_apply(
        {
            "baseline_window_hours": 24,
            "captured_at": "2026-01-01T00:00:00Z",
            "metrics": {"opened_avg": 1.0},
            "missing_metrics": ["throughput_insufficient_cycle_summaries"],
        },
        cfg,
    )
    assert not ok and "missing_metrics" in msg


def test_can_confirm_good():
    ok, _ = can_confirm_good(close_count=15, elapsed_minutes=200, cfg={})
    assert ok
    bad, _ = can_confirm_good(close_count=3, elapsed_minutes=200, cfg={})
    assert not bad


def test_proposal_effective_status():
    assert proposal_effective_status({}) == PROPOSED
    assert proposal_effective_status({"status": "applied"}) == APPLIED


def test_ops_summary():
    props = [
        {"proposal_id": "a", "status": APPLIED, "stored_at": "2026-03-22T10:00:00Z", "application": {"applied_at": "2026-03-22T08:00:00Z"}},
        {"proposal_id": "b", "status": ROLLED_BACK, "stored_at": "2026-03-21T10:00:00Z"},
        {"proposal_id": "c", "status": CONFIRMED_GOOD, "stored_at": "2026-03-20T10:00:00Z"},
    ]
    from datetime import datetime, timezone

    now = datetime(2026, 3, 22, 12, 0, tzinfo=timezone.utc)
    s = ops_summary_from_proposals(props, now_utc=now, min_review_minutes_after_apply=30)
    assert s["counts"]["active_applies"] == 1
    assert s["counts"]["pending_review"] == 1
    assert len(s["recent_rolled_back"]) == 1
