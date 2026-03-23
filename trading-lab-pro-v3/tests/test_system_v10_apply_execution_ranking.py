from __future__ import annotations

import json
from pathlib import Path

import core.system_v10.config as v10cfg
from core.system_v10 import opportunity_ranking as orank


def test_maybe_apply_ranking_filters_and_caps(tmp_path: Path, monkeypatch):
    cfg = tmp_path / "system_v10.v1.json"
    cfg.write_text(
        json.dumps(
            {
                "enabled": True,
                "execution": {"apply_opportunity_ranking": True},
                "phase3_opportunity_ranking": {"top_n_execution_scope": 2},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(v10cfg, "_CONFIG_PATH", cfg)

    bundle = {
        "ranked_opportunities": {
            "execution_scope_top": [
                {"symbol": "ZZZ", "strategy": "mean_reversion", "final_opportunity_score": 0.9},
                {"symbol": "AAA", "strategy": "trend_following", "final_opportunity_score": 0.85},
                {"symbol": "BBB", "strategy": "mean_reversion", "final_opportunity_score": 0.8},
            ]
        }
    }
    exec_in = ["BBB", "AAA", "ZZZ", "CCC"]
    out, meta = orank.maybe_apply_ranking_to_execution_symbols(exec_in, bundle)
    assert meta.get("applied") is True
    assert meta.get("after_n") == 2
    assert out == ["ZZZ", "AAA"]


def test_maybe_apply_skips_when_flag_off(tmp_path: Path, monkeypatch):
    cfg = tmp_path / "system_v10.v1.json"
    cfg.write_text(
        json.dumps({"enabled": True, "execution": {"apply_opportunity_ranking": False}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(v10cfg, "_CONFIG_PATH", cfg)
    bundle = {"ranked_opportunities": {"execution_scope_top": [{"symbol": "X", "strategy": "s"}]}}
    exec_in = ["X", "Y"]
    out, meta = orank.maybe_apply_ranking_to_execution_symbols(exec_in, bundle)
    assert meta.get("applied") is False
    assert out == exec_in
