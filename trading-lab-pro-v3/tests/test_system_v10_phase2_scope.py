from __future__ import annotations

import json
from pathlib import Path

from core.system_v10.scan_snapshot import (
    build_phase2_market_view_kwargs,
    compute_scanner_execution_symbol_diff,
    maybe_write_system_v10_scan_snapshot,
    symbol_union_from_shortlists,
)


def test_symbol_union() -> None:
    u = symbol_union_from_shortlists({"a": ["x", "Y"], "b": ["y"]})
    assert u == {"X", "Y"}


def test_diff_market_vs_execution_scoped() -> None:
    d = compute_scanner_execution_symbol_diff(
        all_strategy_shortlists={"mean_reversion": ["A"], "trend_following": ["B"]},
        execution_scoped_shortlists={"mean_reversion": ["A"], "trend_following": []},
        execution_symbols=["A", "C"],
    )
    assert "B" in d["only_in_market_shortlist_union"]
    assert set(d["in_market_union_not_in_execution_symbols"]) == {"B"}


def test_build_phase2_kwargs_when_single_mode_rows(tmp_path: Path, monkeypatch) -> None:
    cfg_f = tmp_path / "v10.json"
    cfg_f.write_text(json.dumps({"version": 1, "enabled": True}), encoding="utf-8")
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg_f)
    scored_rows = [
        {
            "symbol": "BTC",
            "scores": {"mean_reversion": 0.9, "trend_following": 0.2},
            "best_score": 0.9,
            "best_strategy": "mean_reversion",
            "reasons": {},
            "pass_threshold": {"mean_reversion": True, "trend_following": False},
        }
    ]
    all_rows = [
        {
            "symbol": "BTC",
            "scores": {"mean_reversion": 0.9, "trend_following": 0.8},
            "best_score": 0.9,
            "best_strategy": "mean_reversion",
            "reasons": {},
            "pass_threshold": {"mean_reversion": True, "trend_following": True},
        }
    ]
    exec_ssl = {"mean_reversion": ["BTC"], "trend_following": [], "breakout_momentum": [], "liquidity_sweep_reversal": []}
    kw = build_phase2_market_view_kwargs(
        cfg={"dynamic_shortlist_per_strategy": {"mean_reversion": 8, "trend_following": 8, "breakout_momentum": 8, "liquidity_sweep_reversal": 5}},
        single_mode="mean_reversion",
        scored_rows=scored_rows,
        scored_rows_all_strategies=all_rows,
        execution_strategy_shortlists=exec_ssl,
        thresholds={
            "mean_reversion": 0.45,
            "trend_following": 0.5,
            "breakout_momentum": 0.5,
            "liquidity_sweep_reversal": 0.48,
        },
    )
    assert "trend_following" in kw["market_strategy_shortlists"]
    assert kw["market_strategy_shortlists"]["trend_following"] == ["BTC"]
    assert kw["execution_strategy_shortlists"]["trend_following"] == []


def test_build_phase2_empty_when_single_mode_but_no_dual_rows(tmp_path: Path, monkeypatch) -> None:
    cfg_f = tmp_path / "v10.json"
    cfg_f.write_text(json.dumps({"version": 1, "enabled": True}), encoding="utf-8")
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg_f)
    kw = build_phase2_market_view_kwargs(
        cfg={"dynamic_shortlist_per_strategy": {}},
        single_mode="mean_reversion",
        scored_rows=[{"symbol": "BTC", "scores": {"mean_reversion": 0.9}, "pass_threshold": {}}],
        scored_rows_all_strategies=[],
        execution_strategy_shortlists={},
        thresholds={},
    )
    assert kw == {}


def test_build_phase2_empty_when_v10_disabled(tmp_path: Path, monkeypatch) -> None:
    cfg_f = tmp_path / "v10.json"
    cfg_f.write_text(json.dumps({"version": 1, "enabled": False}), encoding="utf-8")
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg_f)
    kw = build_phase2_market_view_kwargs(
        cfg={},
        single_mode="mean_reversion",
        scored_rows=[{"symbol": "X"}],
        scored_rows_all_strategies=[{"symbol": "X"}],
        execution_strategy_shortlists={},
        thresholds={},
    )
    assert kw == {}
