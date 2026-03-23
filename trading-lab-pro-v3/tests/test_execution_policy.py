from __future__ import annotations

import json
from pathlib import Path
from core.execution import execution_policy as ep
from core.observability.execution_funnel_report import build_execution_funnel_report
from core.strategies.base import StrategySignal


def test_deep_merge_load_policy(tmp_path: Path, monkeypatch):
    p = tmp_path / "execution_policy.v1.json"
    p.write_text(
        json.dumps(
            {
                "enabled": True,
                "entry_confirmation": {
                    "soft_pass_weak_body": {"min_effective_signal_score": 0.99},
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(ep, "_CONFIG_PATH", p)
    cfg = ep.load_execution_policy()
    assert cfg.get("enabled") is True
    assert float((cfg.get("entry_confirmation") or {}).get("soft_pass_weak_body", {}).get("min_effective_signal_score")) == 0.99
    assert "tier_thresholds" in cfg


def test_resolve_tier_top_priority_from_advisory(monkeypatch):
    pol = {"enabled": True, "tier_thresholds": {"top_priority_min_advisory_score": 0.5}}
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)

    def _fake_adv():
        return {
            "advisory_best_candidate": {
                "symbol": "BTCUSDT",
                "strategy": "mean_reversion",
                "final_opportunity_score": 0.9,
            }
        }

    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        _fake_adv,
    )
    t = ep.resolve_execution_priority_tier(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        signal=StrategySignal(
            symbol="BTCUSDT",
            strategy_name="mean_reversion",
            side="long",
            confidence=0.1,
            entry_price=1.0,
            stop_loss=0.9,
            take_profit=1.1,
            rationale="",
            regime="balanced",
        ),
    )
    assert t == "top_priority"


def test_tradability_rescue_only_top_priority(monkeypatch):
    pol = {
        "enabled": True,
        "tradability_rescue": {
            "enabled": True,
            "allow_only_tier": "top_priority",
            "rescue_floor_usd": 10.0,
            "hard_min_mult_vs_eff": 0.92,
        },
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)
    ok, _det = ep.apply_tradability_rescue_decision(
        tier="normal",
        pre_brain_v4_usd=11.0,
        eff_min_trade_usd=2.0,
        required_floor=12.0,
        trigger="below_min_trade_floor",
    )
    assert ok is False
    ok2, det2 = ep.apply_tradability_rescue_decision(
        tier="top_priority",
        pre_brain_v4_usd=11.0,
        eff_min_trade_usd=2.0,
        required_floor=12.0,
        trigger="below_min_trade_floor",
    )
    assert ok2 is True
    assert det2.get("tradability_rescue") is True


def test_funnel_report_smoke(tmp_path: Path):
    log = tmp_path / "x.jsonl"
    log.write_text(
        json.dumps(
            {
                "event": "cycle_execution_summary",
                "ts": "2099-01-01T00:00:00Z",
                "payload": {
                    "candidate_rows_after_strategy_filter": 10,
                    "signals_fired_count": 5,
                    "opened_count": 0,
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rep = build_execution_funnel_report(decision_log_path=log, window_hours=24.0, now_ts=2_000_000_000.0)
    assert rep["funnel_sums"]["sum_signals_fired_count"] == 5
    assert rep["cycles_signals_gt_zero_opens_zero"] == 1


def test_funnel_report_stages_kpi_and_telemetry(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "core.observability.execution_funnel_report._execution_policy_enabled",
        lambda: False,
    )
    log = tmp_path / "y.jsonl"
    lines = [
        {
            "event": "cycle_execution_summary",
            "ts": "2099-01-01T00:00:00Z",
            "payload": {"candidate_rows_after_strategy_filter": 3, "signals_fired_count": 4, "opened_count": 1},
        },
        {
            "event": "entry_rejected",
            "ts": "2099-01-01T00:00:00Z",
            "reason_code": "PRE_BRAIN_TRADABILITY_GUARD",
            "payload": {},
        },
        {
            "event": "entry_gate_soft_fail",
            "ts": "2099-01-01T00:00:00Z",
            "reason_code": "ENTRY_WEAK_BODY",
            "payload": {"stage": "entry_timing"},
        },
        {
            "event": "execution_policy_trace",
            "ts": "2099-01-01T00:00:00Z",
            "reason_code": "EXECUTION_POLICY_SOFT_PASS",
            "payload": {"stage": "entry_timing"},
        },
        {
            "event": "entry_opened",
            "ts": "2099-01-01T00:00:00Z",
            "reason_code": "ENTRY_OPENED",
            "payload": {
                "size_usd": 10.0,
                "execution_kpi": {
                    "entry_timing_pass_tier": "soft",
                    "cooldown_policy_bypass": True,
                    "tradability_rescue_applied": True,
                },
            },
        },
    ]
    log.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    rep = build_execution_funnel_report(decision_log_path=log, window_hours=24.0, now_ts=2_000_000_000.0)
    stages = {x["blocking_stage"]: x["count"] for x in rep["top_entry_reject_by_blocking_stage"]}
    assert stages.get("TRADABILITY_FLOOR") == 1
    gs = rep["entry_gate_soft_fail"]
    assert any(x["stage"] == "entry_timing" for x in gs["by_stage"])
    k = rep["kpi_snapshot"]
    assert k["soft_open_count"] == 1
    assert k["strict_open_count"] == 0
    assert k["cooldown_bypass_open_count"] == 1
    assert k["tradability_rescue_open_count"] == 1
    assert rep["execution_policy_telemetry"]["soft_pass_entry_timing_n"] == 1
    issues = rep["telemetry_sanity"]["issues"]
    assert any("execution_policy.enabled=false" in i for i in issues)
    assert any("execution_kpi soft" in i for i in issues)
