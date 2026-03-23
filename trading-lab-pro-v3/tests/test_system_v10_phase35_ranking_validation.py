from __future__ import annotations

import json
from pathlib import Path

from core.system_v10.ranking_validation import build_ranking_validation_report


def _btc_row() -> dict:
    return {
        "symbol": "BTCUSDT",
        "strategy": "mean_reversion",
        "final_opportunity_score": 0.91,
        "strategy_score": 0.82,
        "tradability_score": 0.7,
        "execution_readiness_score": 1.0,
        "penalty_tier_score": 0.88,
        "portfolio_fit_score": 0.75,
        "reason_tags": [],
        "v10_attribution_hints": {},
    }


def _sol_row() -> dict:
    return {
        "symbol": "SOLUSDT",
        "strategy": "mean_reversion",
        "final_opportunity_score": 0.72,
        "strategy_score": 0.65,
        "tradability_score": 0.6,
        "execution_readiness_score": 0.38,
        "penalty_tier_score": 0.88,
        "portfolio_fit_score": 0.75,
        "reason_tags": [],
        "v10_attribution_hints": {},
    }


def _snapshot() -> dict:
    return {
        "version": 3,
        "written_at_unix": 1_700_000_000,
        "scanner": {
            "ranked_opportunities": {
                "all_strategy_top": [_btc_row(), _sol_row()],
                "execution_scope_top": [_btc_row()],
                "missed_due_to_execution_scope": [_sol_row()],
            }
        },
    }


def test_build_report_no_ranked_returns_error():
    rep = build_ranking_validation_report(snapshot={"scanner": {}}, windows_hours=(24,), now_ts=2_000_000_000.0)
    assert rep.get("ok") is False
    assert rep.get("error") == "no_ranked_opportunities"


def test_ranking_to_execution_matching(tmp_path: Path):
    now_ts = 2_000_000_000.0
    log = tmp_path / "decision_log.jsonl"
    cycle_pl = {
        "strategy_scope_in_cycle": ["mean_reversion"],
        "evaluated_candidate_symbols": ["BTCUSDT", "SOLUSDT"],
        "signals_fired_symbols": ["BTCUSDT"],
    }
    lines = [
        {"event": "cycle_execution_summary", "ts": now_ts - 500.0, "payload": cycle_pl},
        {
            "event": "entry_rejected",
            "ts": now_ts - 400.0,
            "symbol": "BTCUSDT",
            "strategy_name": "mean_reversion",
            "reason_code": "VOLATILITY_GUARD",
            "payload": {"v10_blocking_stage": "MARKET_GUARD"},
        },
    ]
    log.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    rep = build_ranking_validation_report(
        snapshot=_snapshot(),
        decision_log_path=log,
        windows_hours=(24,),
        now_ts=now_ts,
        top_reject_n=5,
        top_blocked_n=10,
    )
    assert rep.get("ok") is True
    w = (rep.get("windows") or {}).get("24h") or {}
    ex = w.get("execution_scope_top") or {}
    assert ex.get("ranked_keys_n") == 1
    assert ex.get("appeared_in_raw_candidates_count") == 1
    assert ex.get("appeared_in_signals_fired_count") == 1
    assert ex.get("appeared_in_entry_opened_count") == 0
    assert ex.get("appeared_in_entry_rejected_count") == 1
    assert (ex.get("top_reject_reason_codes") or [{}])[0].get("key") == "VOLATILITY_GUARD"
    assert (ex.get("top_reject_stages") or [{}])[0].get("key") == "MARKET_GUARD"

    all_g = w.get("all_strategy_top") or {}
    assert all_g.get("ranked_keys_n") == 2
    assert all_g.get("appeared_in_raw_candidates_count") == 2
    assert all_g.get("appeared_in_signals_fired_count") == 1
    assert all_g.get("appeared_in_entry_rejected_count") == 1

    miss = w.get("missed_due_to_execution_scope") or {}
    assert miss.get("appeared_in_raw_candidates_count") == 1
    assert miss.get("appeared_in_signals_fired_count") == 0
    assert miss.get("appeared_in_entry_rejected_count") == 0

    tb = (rep.get("top_ranked_but_blocked") or {}).get("24h") or []
    assert len(tb) == 1
    assert tb[0].get("symbol") == "BTCUSDT"
    assert tb[0].get("phase35_entry_rejected_n") == 1


def test_entry_opened_counts_per_key(tmp_path: Path):
    now_ts = 2_000_000_000.0
    log = tmp_path / "decision_log.jsonl"
    cycle_pl = {
        "strategy_scope_in_cycle": ["mean_reversion"],
        "evaluated_candidate_symbols": ["BTCUSDT"],
        "signals_fired_symbols": [],
    }
    lines = [
        {"event": "cycle_execution_summary", "ts": now_ts - 100.0, "payload": cycle_pl},
        {
            "event": "entry_opened",
            "ts": now_ts - 50.0,
            "symbol": "BTCUSDT",
            "strategy_name": "mean_reversion",
            "reason_code": "",
            "payload": {},
        },
    ]
    log.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    rep = build_ranking_validation_report(
        snapshot=_snapshot(),
        decision_log_path=log,
        windows_hours=(24,),
        now_ts=now_ts,
    )
    ex = ((rep.get("windows") or {}).get("24h") or {}).get("execution_scope_top") or {}
    assert ex.get("appeared_in_entry_opened_count") == 1
    tb = (rep.get("top_ranked_but_blocked") or {}).get("24h") or []
    assert tb == []
