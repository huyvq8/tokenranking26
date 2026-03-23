from __future__ import annotations

from datetime import datetime, timezone

from core.observability.anti_freeze_metrics import (
    build_cycle_anti_freeze_payload,
    reject_severity,
    stale_candidate_freeze_warning,
    summarize_reject_breakdown,
)
from core.observability.anti_freeze_edge_slope import apply_edge_slope_to_decision
from core.observability.penalty_engine import accumulate_penalties, tier_from_final_score
from core.profit.bot_edge_controller import BotEdgeDecision


def test_reject_severity_hard_vs_soft():
    mini = {
        "reject_classification": {
            "hard_reason_codes": ["VOLATILITY_GUARD_BLOCK"],
            "soft_reason_codes": ["BOT_EDGE_MIN_SCORE"],
        }
    }
    assert reject_severity("VOLATILITY_GUARD_BLOCK", mini) == "hard"
    assert reject_severity("BOT_EDGE_MIN_SCORE", mini) == "soft"
    assert reject_severity("CONTEXT_GATE_EXTENSION_SCORE", mini) == "soft"


def test_summarize_reject_breakdown():
    mini = {
        "reject_classification": {
            "hard_reason_codes": ["VOLATILITY_GUARD_BLOCK"],
            "soft_reason_codes": ["BOT_EDGE_MIN_SCORE"],
        }
    }
    r = summarize_reject_breakdown(
        [
            {"reason_code": "VOLATILITY_GUARD_BLOCK"},
            {"reason_code": "BOT_EDGE_MIN_SCORE"},
            {"reason_code": "BOT_EDGE_MIN_SCORE"},
        ],
        cfg=mini,
    )
    assert r["hard_blocked_count"] == 1
    assert r["soft_blocked_count"] == 2


def test_build_cycle_anti_freeze_payload():
    _cfg = {
        "enabled": True,
        "metrics": {"include_in_cycle_summary": True},
        "reject_classification": {
            "hard_reason_codes": ["VOLATILITY_GUARD_BLOCK"],
            "soft_reason_codes": ["BOT_EDGE_MIN_SCORE"],
        },
    }
    p = build_cycle_anti_freeze_payload(
        raw_candidates_count=10,
        rejected_signals=[{"reason_code": "BOT_EDGE_MIN_SCORE"}] * 4
        + [{"reason_code": "VOLATILITY_GUARD_BLOCK"}] * 2,
        shadow_candidates_count=2,
        cfg=_cfg,
    )
    af = p.get("anti_freeze") or {}
    assert af.get("raw_candidates_count") == 10
    assert af.get("hard_blocked_count") == 2
    assert af.get("soft_blocked_count") == 4
    assert af.get("shadow_candidates_count") == 2
    assert isinstance((af.get("reject_learning") or {}), dict)


def test_stale_candidate_freeze_warning():
    now = datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [
        {
            "event": "cycle_execution_summary",
            "ts": ts,
            "payload": {"raw_candidates_count": 3, "signals_fired_count": 0},
        }
    ]
    w = stale_candidate_freeze_warning(rows, hours=4.0, now=now)
    assert w.get("active") is True
    w2 = stale_candidate_freeze_warning(
        [
            {
                "event": "cycle_execution_summary",
                "ts": ts,
                "payload": {"raw_candidates_count": 3, "signals_fired_count": 1},
            }
        ],
        hours=4.0,
        now=now,
    )
    assert w2.get("active") is False


def test_edge_slope_disabled_leaves_decision():
    d = BotEdgeDecision(
        selected_mode="CORE",
        risk_multiplier=1.0,
        tp_profile="normal",
        max_hold_minutes_fast=60,
        max_hold_minutes_core=120,
        min_signal_score=0.62,
        allow_scale_in=True,
        allow_fast_bucket=True,
        max_concurrent_trades=3,
        bot_edge_score=0.55,
        rolling_profit_factor=1.1,
        rolling_trade_count=10,
        reasons=[],
    )
    out = apply_edge_slope_to_decision(d, {"enabled": True, "edge_slope": {"enabled": False}})
    assert out.min_signal_score == 0.62
    assert out.execution_band == "normal"


def test_edge_slope_exploration_lowers_min():
    d = BotEdgeDecision(
        selected_mode="CORE",
        risk_multiplier=1.0,
        tp_profile="normal",
        max_hold_minutes_fast=60,
        max_hold_minutes_core=120,
        min_signal_score=0.62,
        allow_scale_in=True,
        allow_fast_bucket=True,
        max_concurrent_trades=3,
        bot_edge_score=0.46,
        rolling_profit_factor=1.1,
        rolling_trade_count=10,
        reasons=[],
    )
    af = {
        "enabled": True,
        "edge_slope": {
            "enabled": True,
            "bands": [
                {"min_bot_edge_score": 0.62, "band": "normal", "min_signal_delta": 0.0, "risk_mult_scale": 1.0},
                {"min_bot_edge_score": 0.44, "band": "exploration_only", "min_signal_delta": -0.06, "risk_mult_scale": 0.5},
                {"min_bot_edge_score": 0.0, "band": "shadow_only", "min_signal_delta": -0.08, "risk_mult_scale": 0.25},
            ],
        },
    }
    out = apply_edge_slope_to_decision(d, af)
    assert out.execution_band == "exploration_only"
    assert out.min_signal_score < 0.62
    assert out.risk_multiplier < 1.0


def test_penalty_tier():
    assert tier_from_final_score(0.65) == "A"
    assert accumulate_penalties(0.8, [("x", -0.3)])["tier"] == "B"
