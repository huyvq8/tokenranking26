from __future__ import annotations

import json
from pathlib import Path

from core.observability.token_opportunity_scanner_health import (
    aggregate_decision_log_window,
    build_token_opportunity_scanner_health_report,
    filter_rows_since,
    load_decision_log_rows_recent,
)


def test_filter_rows_since_parses_iso_z():
    now = 1_700_000_000.0
    rows = [
        {"event": "x", "ts": "2023-11-14T12:00:00Z"},
        {"event": "y", "ts": "2099-01-01T00:00:00Z"},
    ]
    # 2023 row before cutoff if cutoff is now
    out = filter_rows_since(rows, now)
    assert len(out) == 1
    assert out[0]["event"] == "y"


def test_aggregate_decision_log_window_counts(tmp_path: Path):
    log = tmp_path / "decision_log.jsonl"
    pl = {
        "evaluated_strategy_rows_total": 10,
        "raw_candidates_count": 2,
        "signals_fired_count": 1,
        "opened_count": 0,
        "rejected_count": 1,
        "signals_fired_symbols": ["BTC"],
        "opened_symbols": [],
        "rejected_symbols_sample": [{"symbol": "ETH", "reason_code": "BOT_EDGE_MIN_SCORE"}],
    }
    log.write_text(
        json.dumps({"event": "cycle_execution_summary", "ts": "2099-01-01T00:00:01Z", "payload": pl})
        + "\n"
        + json.dumps(
            {
                "event": "entry_rejected",
                "ts": "2099-01-01T00:00:02Z",
                "reason_code": "VOLATILITY_GUARD",
                "payload": {},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rows = load_decision_log_rows_recent(log)
    agg = aggregate_decision_log_window(rows, cutoff_ts=0.0)
    assert agg["cycle_execution_summary_events_n"] == 1
    assert agg["sum_raw_candidates"] == 2
    assert agg["sum_signals_fired"] == 1
    assert agg["entry_rejected_events_n"] == 1
    assert agg["top_reason_codes_entry_rejected"][0]["key"] == "VOLATILITY_GUARD"
    assert agg["top_reason_codes_rejected_sample"][0]["key"] == "BOT_EDGE_MIN_SCORE"


def test_build_report_with_snapshot_override():
    snap = {
        "updated_at_unix": 1_700_000_000,
        "degraded": False,
        "degraded_reasons": [],
        "execution_symbols": ["BTC", "ETH"],
        "manual_symbols": ["BTC"],
        "dynamic_symbols": ["ETH"],
        "universe_summary": {
            "perpetual_symbols_count": 200,
            "eligible_liquidity_count": 80,
            "pre_rank_pool_size": 50,
            "scored_symbols_n": 12,
            "dynamic_candidates_passing_any_strategy_n": 3,
        },
        "strategy_shortlists": {"mean_reversion": ["A", "B"], "trend_following": []},
        "excluded_samples": [{"symbol": "X", "reason_codes": ["KLINES_1H_EMPTY_OR_FAILED"]}],
    }
    rep = build_token_opportunity_scanner_health_report(
        snapshot_override=snap,
        decision_log_path=Path("/nonexistent/decision_log.jsonl"),
    )
    assert rep["snapshot_present"] is True
    assert rep["funnel_from_snapshot"]["execution_symbols_n"] == 2
    assert rep["strategy_shortlist_symbol_counts"]["mean_reversion"] == 2
    assert rep["top_excluded_reason_codes_snapshot"]
    assert "final_interpretation" in rep
