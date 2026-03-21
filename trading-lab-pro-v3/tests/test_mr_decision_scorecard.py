from datetime import datetime, timezone

from core.observability.mr_decision_scorecard import build_mr_decision_scorecard


def _bar(t0: int, o: float, h: float, low: float, c: float):
    return [t0, o, h, low, c, 1.0]


def test_scorecard_aggregate_rates():
    rej_ms = int(datetime(2025, 6, 1, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)
    klines_hit_tp = [
        _bar(rej_ms, 100, 101, 99, 100),
        _bar(rej_ms + 3_600_000, 100, 106, 99, 105),
    ]
    klines_hit_sl = [
        _bar(rej_ms, 100, 101, 99, 100),
        _bar(rej_ms + 3_600_000, 100, 100.5, 94, 95),
    ]

    def fetch(sym: str, lim: int):
        if sym == "AAA":
            return klines_hit_tp
        if sym == "BBB":
            return klines_hit_sl
        return []

    _snap = {
        "mr_reject_sizing_snapshot_version": 1,
        "risk_fraction_if_taken": 0.02,
        "final_notional_pct_of_equity": 0.1,
        "stop_distance_pct": 0.05,
    }
    rows = [
        {
            "ts": "2025-06-01T12:00:00Z",
            "event": "entry_rejected",
            "strategy_name": "mean_reversion",
            "reason_code": "CANDIDATE_LOW_PLANNED_R",
            "symbol": "AAA",
            "payload": {
                "entry_price": 100.0,
                "stop_loss": 95.0,
                "take_profit": 105.0,
                "planned_r_multiple": 0.75,
                "min_candidate_r_multiple": 1.0,
                "native_signal": {"regime": "balanced"},
                "mr_reject_sizing_snapshot": _snap,
            },
        },
        {
            "ts": "2025-06-01T13:00:00Z",
            "event": "entry_rejected",
            "strategy_name": "mean_reversion",
            "reason_code": "CANDIDATE_LOW_PLANNED_R",
            "symbol": "BBB",
            "payload": {
                "entry_price": 100.0,
                "stop_loss": 95.0,
                "take_profit": 110.0,
                "planned_r_multiple": 0.5,
                "min_candidate_r_multiple": 1.0,
                "native_signal": {"regime": "risk_off"},
                "mr_reject_sizing_snapshot": _snap,
            },
        },
    ]

    fixed_now = datetime(2025, 6, 2, tzinfo=timezone.utc)
    sc = build_mr_decision_scorecard(
        rows,
        fetch_klines=fetch,
        max_replays=10,
        now=fixed_now,
    )
    low = sc["reject_types"]["CANDIDATE_LOW_PLANNED_R"]
    assert low["replay_sample_size"] == 2
    assert low["missed_winner_rate"] == 0.5
    assert low["good_reject_rate"] == 0.5
    assert "ev_summary" in sc
    evg = sc["ev_summary"]["global"]["strict"]
    assert evg.get("sample_size") == 2
    assert evg.get("expected_r_if_taken") is not None
    assert "capital_impact_summary" in sc
    cgs = sc["capital_impact_summary"]["global"]["strict"]
    assert cgs.get("sample_size_with_sizing") == 2
    assert cgs.get("expected_equity_impact_if_taken") is not None
