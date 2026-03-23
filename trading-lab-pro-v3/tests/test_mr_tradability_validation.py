"""MR tradability validation report (cohorts, counters, guardrails)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.observability import mr_tradability_validation as mtv


def test_scan_reject_below_tradable(tmp_path: Path):
    log = tmp_path / "decision_log.jsonl"
    row = {
        "ts": "2025-01-15T12:00:00Z",
        "event": "entry_rejected",
        "symbol": "BTC",
        "strategy_name": "mean_reversion",
        "payload": {
            "sizing_trace": {
                "post_sizing_modifier_chain": {
                    "after_under_risk_usd": 3.0,
                    "after_tradable_clamp_usd": 3.0,
                    "effective_min_trade_usd": 12.0,
                }
            }
        },
    }
    log.write_text(json.dumps(row) + "\n", encoding="utf-8")
    rows = mtv.load_decision_log_rows(log)
    c = mtv._scan_reject_below_tradable(rows, strategy_name="mean_reversion")
    assert c["below_tradable_after_under_risk_count"] == 1
    assert c["below_tradable_after_clamp_count"] == 1


def test_compressor_attribution_for_window():
    rows = [
        {
            "event": "entry_rejected",
            "strategy_name": "mean_reversion",
            "payload": {
                "sizing_trace": {
                    "sizing_reject_classification": {"primary_compressor_stage": "under_risk_cap"},
                    "post_sizing_modifier_chain": {"first_stage_below_tradable": "after_tradable_clamp"},
                }
            },
        },
        {
            "event": "entry_rejected",
            "strategy_name": "mean_reversion",
            "payload": {
                "sizing_trace": {
                    "sizing_reject_classification": {"primary_compressor_stage": "under_risk_cap"},
                    "post_sizing_modifier_chain": {"first_stage_below_tradable": "after_under_risk_usd"},
                }
            },
        },
        {
            "event": "entry_opened",
            "strategy_name": "mean_reversion",
            "payload": {
                "tradable_floor_clamp_applied": True,
                "mr_tradability_config_fingerprint": {"fingerprint_hash": "abc123"},
            },
        },
    ]
    ca = mtv._compressor_attribution_for_window(rows, strategy_name="mean_reversion")
    assert ca["by_primary_compressor_stage"]["under_risk_cap"] == 2
    assert ca["by_first_stage_below_tradable"]["after_tradable_clamp"] == 1
    assert ca["by_first_stage_below_tradable"]["after_under_risk_usd"] == 1
    assert ca["entry_opened_with_clamp_by_fingerprint_hash"]["abc123"] == 1


def test_guardrails_clamp_rate_high():
    cohorts = {
        "normal_opened": {"n_closed": 10, "fast_stopout_rate_15m": 0.1},
        "opened_with_tradable_floor_clamp": {"n_closed": 10, "fast_stopout_rate_15m": 0.16},
        "opened_with_mr_adaptive_short_cooldown": {},
    }
    counters = {"clamp_usage_rate": 0.5}
    g = mtv._guardrails(counters, cohorts, {})
    codes = {x.get("code") for x in g}
    assert "CLAMP_USAGE_RATE_HIGH" in codes
    assert "CLAMP_COHORT_FAST_STOPOUT_ELEVATED" in codes


def test_build_report_smoke(tmp_path: Path):
    now = datetime.now(timezone.utc)
    ts = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    log = tmp_path / "l.jsonl"
    opens = [
        {
            "ts": ts,
            "event": "entry_opened",
            "strategy_name": "mean_reversion",
            "symbol": "X",
            "payload": {"open_trade_id": 1, "tradable_floor_clamp_applied": True},
        },
        {
            "ts": ts,
            "event": "entry_opened",
            "strategy_name": "mean_reversion",
            "symbol": "Y",
            "payload": {
                "open_trade_id": 2,
                "reentry_reason_code": mtv.MR_ADAPTIVE_SHORT_COOLDOWN_REASON,
            },
        },
        {
            "ts": ts,
            "event": "entry_opened",
            "strategy_name": "mean_reversion",
            "symbol": "Z",
            "payload": {"open_trade_id": 3},
        },
    ]
    log.write_text("\n".join(json.dumps(r) for r in opens) + "\n", encoding="utf-8")

    db = MagicMock()
    with patch.object(mtv, "fetch_close_trade_for_open", return_value=None):
        rep = mtv.build_mr_tradability_validation_report(
            db,
            hours_list=(24.0,),
            log_path=log,
            strategy_name="mean_reversion",
        )
    assert "24h" in rep["windows"]
    assert "recommendation" in rep["windows"]["24h"]
    assert "compressor_attribution" in rep["windows"]["24h"]
    assert "config_fingerprint" in rep
    assert "overall_recommendation" in rep
    c = rep["windows"]["24h"]["counters"]
    assert c["opened_count"] == 3
    assert c["clamp_usage_count"] == 1
    assert c["reentry_short_cooldown_count"] == 1
