from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import core.system_v10.advisory_outcome_comparison as aoc
from core.system_v10.advisory_outcome_comparison import (
    build_advisory_outcome_comparison_report,
    forward_close_to_close_return,
)


def _kl(open_ms: int, close: float) -> SimpleNamespace:
    return SimpleNamespace(open_time_ms=open_ms, close=close)


def test_forward_close_to_close_return_basic():
    intr = 3_600_000
    t0_ms = 10_800_000_000
    # bars end at t0_ms and t0_ms+intr
    klines = [
        _kl(t0_ms - 2 * intr, 99.0),
        _kl(t0_ms - intr, 100.0),
        _kl(t0_ms, 110.0),
    ]
    t0 = t0_ms / 1000.0
    r = forward_close_to_close_return(
        klines, t0_unix=t0, horizon_sec=3600.0, interval_ms=intr
    )
    assert r is not None
    assert abs(r - 0.10) < 1e-9


def test_execution_and_advisory_candidate_helpers():
    pl = {
        "advisory_best_candidate": {"symbol": "btcusdt", "strategy": "mean_reversion"},
        "execution_reality_vs_advisory": {
            "opened_positions_slim": [],
            "signals_fired_slim": [{"symbol": "ETHUSDT", "strategy_name": "trend_following"}],
        },
    }
    adv = aoc._advisory_candidate(pl)
    assert adv == ("BTCUSDT", "mean_reversion")
    exe = aoc._execution_candidate(pl)
    assert exe == ("ETHUSDT", "trend_following", "signals_fired")

    pl2 = {
        "execution_reality_vs_advisory": {
            "opened_positions_slim": [{"symbol": "X", "strategy_name": "mean_reversion"}],
        }
    }
    exe2 = aoc._execution_candidate(pl2)
    assert exe2 == ("X", "mean_reversion", "opened")


def test_build_report_advisory_beats_with_mock_klines(tmp_path: Path):
    intr = 3_600_000
    t0_ms = 10_800_000_000
    t0 = t0_ms / 1000.0
    now_ts = t0 + 20_000.0

    def fetcher(sym: str, interval: str, limit: int) -> list:
        if interval != "1h":
            return []
        if sym == "ADVUSDT":
            closes = [99.0, 100.0, 110.0]
        elif sym == "EXUSDT":
            closes = [99.0, 100.0, 105.0]
        elif sym == "MISUSDT":
            closes = [99.0, 100.0, 120.0]
        else:
            return []
        return [
            _kl(t0_ms - 2 * intr, closes[0]),
            _kl(t0_ms - intr, closes[1]),
            _kl(t0_ms, closes[2]),
        ]

    payload = {
        "emitted_at_unix": int(t0),
        "advisory_best_candidate": {
            "symbol": "ADVUSDT",
            "strategy": "mean_reversion",
            "final_opportunity_score": 0.9,
        },
        "execution_reality_vs_advisory": {
            "opened_positions_slim": [],
            "signals_fired_slim": [{"symbol": "EXUSDT", "strategy_name": "mean_reversion"}],
        },
        "missed_due_to_execution_scope_context": {
            "advisory_used_all_strategy_fallback": True,
            "missed_scope_stronger_than_chosen": [
                {"symbol": "MISUSDT", "strategy": "mean_reversion", "final_opportunity_score": 0.95}
            ],
        },
    }
    log = tmp_path / "decision_log.jsonl"
    log.write_text(
        json.dumps(
            {
                "event": "cycle_execution_summary",
                "ts": "2099-01-01T00:00:00Z",
                "payload": {"bot_edge": {"execution_band": "normal", "selected_mode": "core"}},
            }
        )
        + "\n"
        + json.dumps({"event": "advisory_decision", "ts": "2099-01-01T00:00:01Z", "payload": payload})
        + "\n",
        encoding="utf-8",
    )

    rep = build_advisory_outcome_comparison_report(
        decision_log_path=log,
        now_ts=now_ts,
        klines_fetcher=fetcher,
        horizons=["1h"],
        tie_epsilon_pct=0.0001,
        max_advisory_events=50,
    )
    assert rep.get("ok") is True
    o1 = (rep.get("overall") or {}).get("1h") or {}
    assert o1.get("advisory_beats_execution_count") == 1
    assert o1.get("execution_beats_advisory_count") == 0
    assert rep.get("missed_due_to_scope_outperformed_total_n", 0) >= 1
    br = rep.get("breakdown_by_regime") or {}
    assert "normal:core" in br
    fb = rep.get("breakdown_by_scope_fallback") or {}
    assert "fallback_true" in fb


def test_no_execution_yields_no_comparison(tmp_path: Path):
    intr = 3_600_000
    t0_ms = 10_800_000_000
    t0 = t0_ms / 1000.0
    now_ts = t0 + 20_000.0

    def fetcher(sym: str, interval: str, limit: int) -> list:
        return [
            _kl(t0_ms - 2 * intr, 99.0),
            _kl(t0_ms - intr, 100.0),
            _kl(t0_ms, 110.0),
        ]

    payload = {
        "emitted_at_unix": int(t0),
        "advisory_best_candidate": {"symbol": "ADVUSDT", "strategy": "mean_reversion"},
        "execution_reality_vs_advisory": {
            "opened_positions_slim": [],
            "signals_fired_slim": [],
        },
    }
    log = tmp_path / "dl.jsonl"
    log.write_text(
        json.dumps({"event": "advisory_decision", "ts": "2099-01-01T00:00:01Z", "payload": payload}) + "\n",
        encoding="utf-8",
    )
    rep = build_advisory_outcome_comparison_report(
        decision_log_path=log,
        now_ts=now_ts,
        klines_fetcher=fetcher,
        horizons=["1h"],
    )
    o1 = (rep.get("overall") or {}).get("1h") or {}
    assert o1.get("no_comparison_count") == 1
