from __future__ import annotations

import json
from datetime import datetime, timezone

from core.observability import reentry_analytics as ra


def test_row_has_reentry_fields():
    assert not ra.row_has_reentry_fields({"event": "entry_rejected", "payload": {}})
    assert ra.row_has_reentry_fields(
        {"event": "entry_rejected", "payload": {"reentry_override_applied": True}}
    )


def test_aggregate_reentry_metrics(tmp_path):
    log = tmp_path / "dl.jsonl"
    row = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "event": "entry_rejected",
        "symbol": "BTC",
        "strategy_name": "trend_following",
        "reason_code": "ENTRY_COOLDOWN",
        "payload": {
            "reentry_override_applied": True,
            "reentry_decision": "block",
            "cooldown_base_seconds": 900,
            "cooldown_effective_seconds": 1800,
            "previous_trade_exit_reason": "sl",
        },
    }
    log.write_text(json.dumps(row) + "\n", encoding="utf-8")
    rows = ra.load_decision_log_rows(log)
    out = ra.aggregate_reentry_metrics(rows, hours=24)
    assert out["decision_distribution"].get("block") == 1
    assert out["cooldown_stats"]["sample_size_effective"] == 1
    assert out["by_previous_exit_reason"].get("sl") == 1


def test_effective_decision_label_strict_bypass():
    assert ra.effective_decision_label({"reentry_strict_bypass": True}) == "allow_strict"
    assert ra.effective_decision_label({"reentry_decision": "allow"}) == "allow"


def test_build_reentry_report_without_replay(tmp_path):
    log = tmp_path / "dl.jsonl"
    log.write_text("", encoding="utf-8")
    rep = ra.build_reentry_report(hours=24, log_path=log)
    assert "decision_distribution" in rep
    assert rep.get("missed_continuation_rate") is None
    assert "adaptive_reentry_assessment" in rep
    assert rep["adaptive_reentry_assessment"]["adaptive_reentry_assessment"] == "insufficient_sample"
    assert "mean_reversion" in (rep.get("by_strategy_family") or {})


def test_assess_too_strict_when_missed_high():
    a = ra.assess_adaptive_reentry(
        reentry_annotated_events=30,
        strict_performance={"allow_strict_win": 3, "allow_strict_loss": 1, "allow_strict_be": 1, "allow_strict_win_rate": 0.6},
        forward_replay={"replay_sample_size": 10, "missed_continuation_rate": 0.5, "revenge_prevention_rate": 0.4},
        missed_continuation_rate=0.5,
        revenge_prevention_rate=0.4,
    )
    assert a["adaptive_reentry_assessment"] == "too_strict"


def test_assess_too_loose_when_revenge_low():
    a = ra.assess_adaptive_reentry(
        reentry_annotated_events=30,
        strict_performance={"allow_strict_win": 4, "allow_strict_loss": 0, "allow_strict_be": 1, "allow_strict_win_rate": 0.8},
        forward_replay={"replay_sample_size": 10, "missed_continuation_rate": 0.1, "revenge_prevention_rate": 0.15},
        missed_continuation_rate=0.1,
        revenge_prevention_rate=0.15,
    )
    assert a["adaptive_reentry_assessment"] == "too_loose"


def test_aggregate_reentry_metrics_filters_strategy(tmp_path):
    log = tmp_path / "dl.jsonl"
    rows = [
        {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "event": "entry_rejected",
            "symbol": "BTC",
            "strategy_name": "trend_following",
            "reason_code": "ENTRY_COOLDOWN",
            "payload": {"reentry_decision": "block", "reentry_override_applied": True},
        },
        {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "event": "entry_rejected",
            "symbol": "ETH",
            "strategy_name": "mean_reversion",
            "reason_code": "ENTRY_COOLDOWN",
            "payload": {"reentry_decision": "allow", "reentry_override_applied": True},
        },
    ]
    log.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    loaded = ra.load_decision_log_rows(log)
    t = ra.aggregate_reentry_metrics(loaded, hours=24, strategy_name="trend_following")
    assert t["decision_distribution"].get("block") == 1
    assert "mean_reversion" not in t.get("by_strategy", {})
