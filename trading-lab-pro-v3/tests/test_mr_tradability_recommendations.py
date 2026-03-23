"""Advisory recommendation rules for MR tradability validation."""
from __future__ import annotations

from core.observability.mr_tradability_validation import (
    build_window_recommendation,
    summarize_overall_validation_status,
)


def test_reco_insufficient_opens_watch():
    r = build_window_recommendation(
        counters={"opened_count": 2},
        cohorts={},
        guardrails=[],
        reco_thresholds={"min_opened_for_reco": 5},
    )
    assert r["status"] == "watch"
    assert "Chưa đủ mẫu" in r["reasons"][0]
    assert r["suggested_next_config_moves"] == []


def test_reco_fast_stop_elevated_warning_tighten_clamp():
    guardrails = [
        {
            "level": "warn",
            "code": "CLAMP_COHORT_FAST_STOPOUT_ELEVATED",
            "message": "x",
        }
    ]
    cohorts = {
        "normal_opened": {"n_closed": 10, "fast_stopout_rate_15m": 0.08},
        "opened_with_tradable_floor_clamp": {"n_closed": 10, "fast_stopout_rate_15m": 0.20},
        "opened_with_mr_adaptive_short_cooldown": {},
    }
    r = build_window_recommendation(
        counters={"opened_count": 30, "clamp_usage_rate": 0.5},
        cohorts=cohorts,
        guardrails=guardrails,
        reco_thresholds={"min_opened_for_reco": 5},
    )
    assert r["status"] == "warning"
    actions = {m["action"] for m in r["suggested_next_config_moves"]}
    assert "tighten_tradable_floor_clamp_eligibility" in actions
    assert "consider_slight_increase_defensive_risk_multiplier" not in actions
    assert "keep_or_slightly_relax_mr_adaptive_cooldown" not in actions


def test_reco_high_clamp_usage_fs_ok_suggests_defensive_mult():
    cohorts = {
        "normal_opened": {"n_closed": 10, "fast_stopout_rate_15m": 0.10, "win_rate": 0.5},
        "opened_with_tradable_floor_clamp": {"n_closed": 10, "fast_stopout_rate_15m": 0.11, "win_rate": 0.45},
        "opened_with_mr_adaptive_short_cooldown": {"n_closed": 0},
    }
    r = build_window_recommendation(
        counters={"opened_count": 25, "clamp_usage_rate": 0.45},
        cohorts=cohorts,
        guardrails=[],
        reco_thresholds={
            "min_opened_for_reco": 5,
            "clamp_usage_rate_suggest_defensive_mult": 0.30,
            "min_closed_for_clamp_fs_compare": 8,
        },
    )
    assert r["status"] in ("watch", "healthy")
    actions = [m["action"] for m in r["suggested_next_config_moves"]]
    assert "consider_slight_increase_defensive_risk_multiplier" in actions


def test_reco_mr_cohort_good_suggests_keep_or_relax():
    cohorts = {
        "normal_opened": {"n_closed": 10, "win_rate": 0.40, "fast_stopout_rate_15m": 0.05},
        "opened_with_tradable_floor_clamp": {"n_closed": 0},
        "opened_with_mr_adaptive_short_cooldown": {"n_closed": 6, "win_rate": 0.38},
    }
    r = build_window_recommendation(
        counters={"opened_count": 20, "clamp_usage_rate": 0.0},
        cohorts=cohorts,
        guardrails=[],
        reco_thresholds={"min_opened_for_reco": 5, "min_mr_closed_for_reco": 5},
    )
    actions = {m["action"] for m in r["suggested_next_config_moves"]}
    assert "keep_or_slightly_relax_mr_adaptive_cooldown" in actions


def test_reco_mr_cohort_bad_win_rate_no_relax():
    cohorts = {
        "normal_opened": {"n_closed": 10, "win_rate": 0.50},
        "opened_with_tradable_floor_clamp": {"n_closed": 0},
        "opened_with_mr_adaptive_short_cooldown": {"n_closed": 8, "win_rate": 0.30},
    }
    r = build_window_recommendation(
        counters={"opened_count": 25, "clamp_usage_rate": 0.0},
        cohorts=cohorts,
        guardrails=[],
        reco_thresholds={"min_opened_for_reco": 5, "min_mr_closed_for_reco": 5},
    )
    actions = {m["action"] for m in r["suggested_next_config_moves"]}
    assert "keep_or_slightly_relax_mr_adaptive_cooldown" not in actions
    assert any("kém hơn normal" in x for x in r["reasons"])


def test_summarize_overall_picks_worst_window():
    windows = {
        "7d": {"recommendation": {"status": "healthy", "reasons": [], "suggested_next_config_moves": []}},
        "24h": {"recommendation": {"status": "warning", "reasons": ["x"], "suggested_next_config_moves": []}},
    }
    o = summarize_overall_validation_status(windows)
    assert o["status"] == "warning"
    assert o["source_window"] == "24h"
