from __future__ import annotations

import json
from pathlib import Path

from core.system_v10.opportunity_ranking import (
    build_phase3_ranked_opportunities_bundle,
    is_phase3_opportunity_ranking_enabled,
)
from core.system_v10.scan_snapshot import maybe_write_system_v10_scan_snapshot


def _row_btc() -> dict:
    return {
        "symbol": "BTC",
        "scores": {
            "mean_reversion": 0.9,
            "trend_following": 0.2,
            "breakout_momentum": 0.1,
            "liquidity_sweep_reversal": 0.1,
        },
        "pass_threshold": {
            "mean_reversion": True,
            "trend_following": False,
            "breakout_momentum": False,
            "liquidity_sweep_reversal": False,
        },
        "best_score": 0.9,
        "best_strategy": "mean_reversion",
        "reasons": {},
    }


def test_phase3_disabled_returns_empty(tmp_path: Path, monkeypatch) -> None:
    cfg_f = tmp_path / "v10.json"
    cfg_f.write_text(
        json.dumps({"version": 1, "enabled": True, "phase3_opportunity_ranking": {"enabled": False}}),
        encoding="utf-8",
    )
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg_f)
    assert is_phase3_opportunity_ranking_enabled() is False
    out = build_phase3_ranked_opportunities_bundle(
        cfg_universe={"dynamic_shortlist_per_strategy": {}},
        single_mode=None,
        scored_rows=[_row_btc()],
        scored_rows_all_strategies=[],
        thresholds={"mean_reversion": 0.45, "trend_following": 0.5, "breakout_momentum": 0.5, "liquidity_sweep_reversal": 0.48},
        execution_symbols=["BTC"],
    )
    assert out == {}


def test_phase3_deterministic_order(tmp_path: Path, monkeypatch) -> None:
    cfg_f = tmp_path / "v10.json"
    cfg_f.write_text(
        json.dumps(
            {
                "version": 1,
                "enabled": True,
                "phase3_opportunity_ranking": {
                    "enabled": True,
                    "top_n_all_strategy": 10,
                    "top_n_execution_scope": 10,
                    "top_n_missed": 10,
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg_f)
    monkeypatch.setattr(
        "core.system_v10.opportunity_ranking._penalty_tier_advisory_score",
        lambda: (0.9, ["PENALTY_TEST"]),
    )
    th = {
        "mean_reversion": 0.45,
        "trend_following": 0.5,
        "breakout_momentum": 0.5,
        "liquidity_sweep_reversal": 0.48,
    }
    rows = [
        {
            "symbol": "AAA",
            "scores": {k: (0.95 if k == "mean_reversion" else 0.1) for k in th},
            "pass_threshold": {k: (k == "mean_reversion") for k in th},
            "best_score": 0.95,
            "best_strategy": "mean_reversion",
            "reasons": {},
        },
        {
            "symbol": "BBB",
            "scores": {k: (0.85 if k == "mean_reversion" else 0.1) for k in th},
            "pass_threshold": {k: (k == "mean_reversion") for k in th},
            "best_score": 0.85,
            "best_strategy": "mean_reversion",
            "reasons": {},
        },
    ]
    a = build_phase3_ranked_opportunities_bundle(
        cfg_universe={"dynamic_shortlist_per_strategy": {}},
        single_mode=None,
        scored_rows=rows,
        scored_rows_all_strategies=[],
        thresholds=th,
        execution_symbols=["AAA"],
    )
    b = build_phase3_ranked_opportunities_bundle(
        cfg_universe={"dynamic_shortlist_per_strategy": {}},
        single_mode=None,
        scored_rows=rows,
        scored_rows_all_strategies=[],
        thresholds=th,
        execution_symbols=["AAA"],
    )
    assert a == b
    top = a["ranked_opportunities"]["all_strategy_top"]
    assert top[0]["symbol"] == "AAA"
    assert top[1]["symbol"] == "BBB"
    ex = a["ranked_opportunities"]["execution_scope_top"]
    assert len(ex) == 1 and ex[0]["symbol"] == "AAA"
    missed = a["ranked_opportunities"]["missed_due_to_execution_scope"]
    assert any(m["symbol"] == "BBB" for m in missed)


def test_snapshot_version_3_when_ranked_present(tmp_path: Path, monkeypatch) -> None:
    cfg_f = tmp_path / "v10.json"
    cfg_f.write_text(json.dumps({"version": 1, "enabled": True}), encoding="utf-8")
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg_f)
    out_p = tmp_path / "scan.json"
    monkeypatch.setattr("core.system_v10.scan_snapshot._snapshot_path", lambda: out_p)
    ranked = {
        "schema_phase": 3,
        "all_strategy_top": [],
        "execution_scope_top": [],
        "missed_due_to_execution_scope": [],
    }
    snap = {
        "updated_at_unix": 1,
        "execution_symbols": [],
        "strategy_shortlists": {},
        "universe_summary": {},
        "excluded_samples": [],
        "execution_details": [],
    }
    assert maybe_write_system_v10_scan_snapshot(snap, ranked_opportunities=ranked) is True
    data = json.loads(out_p.read_text(encoding="utf-8"))
    assert data["version"] == 3
    assert data["scanner"]["ranked_opportunities"] == ranked
