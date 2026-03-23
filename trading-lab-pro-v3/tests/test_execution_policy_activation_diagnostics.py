from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.execution import execution_policy as ep
from core.observability.execution_funnel_report import build_execution_funnel_report, _eff_score_bucket_label
import core.observability.execution_policy_diagnostics as epdiag
from core.observability.execution_policy_diagnostics import execution_policy_config_snapshot
from core.strategies.base import StrategySignal


def test_eff_score_bucket_label():
    assert _eff_score_bucket_label(None) == "missing"
    assert _eff_score_bucket_label("x") == "missing"
    assert _eff_score_bucket_label(0.55) == "lt_0.6"
    assert _eff_score_bucket_label(0.65) == "0.6_0.7"
    assert _eff_score_bucket_label(0.95) == "gte_0.9"


def test_try_cooldown_denial_planned_r_none(monkeypatch):
    pol = {
        "enabled": True,
        "cooldown": {
            "strong_bypass": {
                "enabled": True,
                "allow_tiers": ["top_priority"],
                "min_effective_signal_score": 0.1,
                "min_planned_r_multiple": 0.82,
            }
        },
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)
    sig = StrategySignal(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        side="long",
        confidence=0.99,
        entry_price=1.0,
        stop_loss=0.9,
        take_profit=1.1,
        rationale="",
        regime="balanced",
    )
    ok, meta = ep.try_cooldown_policy_bypass(
        symbol="BTCUSDT",
        tier="top_priority",
        signal=sig,
        planned_r_multiple_val=None,
    )
    assert ok is False
    assert meta.get("denial_reason") == "planned_r_multiple_required_for_bypass"


def test_soft_pass_denial_tier_not_allowed(monkeypatch):
    pol = {
        "enabled": True,
        "entry_confirmation": {
            "soft_pass_weak_body": {
                "enabled": True,
                "allow_tiers": ["strong", "top_priority"],
                "min_effective_signal_score": 0.01,
            }
        },
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)
    sig = StrategySignal(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        side="long",
        confidence=0.99,
        entry_price=1.0,
        stop_loss=0.9,
        take_profit=1.1,
        rationale="",
        regime="balanced",
    )
    ok, meta = ep.should_soft_pass_weak_body(tier="normal", signal=sig)
    assert ok is False
    assert meta.get("denial_reason") == "tier_not_allowed"


def test_execution_policy_config_snapshot_reflects_loader(monkeypatch, tmp_path: Path):
    p = tmp_path / "execution_policy.v1.json"
    p.write_text(json.dumps({"enabled": True, "version": 99}), encoding="utf-8")
    monkeypatch.setattr(ep, "_CONFIG_PATH", p)
    monkeypatch.setattr(epdiag, "_POLICY_PATH", p)
    snap = execution_policy_config_snapshot()
    assert snap.get("enabled") is True
    assert snap.get("execution_policy.enabled") is True
    assert "config_path" in snap
    assert snap.get("config_mtime_unix") is not None


def test_funnel_activation_rollups(tmp_path: Path):
    log = tmp_path / "act.jsonl"
    lines = [
        {
            "event": "advisory_decision",
            "ts": "2099-01-01T00:00:00Z",
            "symbol": "BTCUSDT",
            "strategy_name": "mean_reversion",
            "payload": {
                "status": "OK",
                "advisory_best_candidate": {"symbol": "BTCUSDT", "strategy": "mean_reversion"},
                "execution_reality_vs_advisory": {"advisory_signals_fired_match": True},
            },
        },
        {
            "event": "execution_policy_activation",
            "ts": "2099-01-01T00:00:01Z",
            "strategy_name": "mean_reversion",
            "symbol": "BTCUSDT",
            "payload": {
                "phase": "tier_resolved",
                "tier": "strong",
                "effective_signal_score": 0.85,
                "planned_r_multiple_is_none": True,
                "side": "long",
            },
        },
        {
            "event": "execution_policy_activation",
            "ts": "2099-01-01T00:00:01Z",
            "strategy_name": "mean_reversion",
            "payload": {
                "phase": "cooldown_hit",
                "effective_signal_score": 0.85,
                "planned_r_multiple_is_none": True,
                "effective_signal_score_bucket": "0.8_0.9",
            },
        },
        {
            "event": "execution_policy_activation",
            "ts": "2099-01-01T00:00:02Z",
            "payload": {
                "phase": "soft_pass_eval",
                "tier": "strong",
                "applied": False,
                "denial_reason": "tier_not_allowed",
            },
        },
        {
            "event": "execution_policy_activation",
            "ts": "2099-01-01T00:00:02Z",
            "strategy_name": "mean_reversion",
            "payload": {
                "phase": "cooldown_bypass_eval",
                "tier": "top_priority",
                "applied": False,
                "denial_reason": "planned_r_multiple_required_for_bypass",
                "planned_r_multiple_is_none": True,
            },
        },
        {
            "event": "entry_rejected",
            "ts": "2099-01-01T00:00:03Z",
            "symbol": "BTCUSDT",
            "strategy_name": "mean_reversion",
            "reason_code": "ENTRY_COOLDOWN",
            "payload": {
                "cooldown_bypass_denial_reason": "planned_r_multiple_required_for_bypass",
                "execution_priority_tier": "top_priority",
            },
        },
    ]
    log.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    rep = build_execution_funnel_report(decision_log_path=log, window_hours=24.0, now_ts=2_000_000_000.0)
    ar = rep.get("execution_policy_activation_rollups") or {}
    tiers = {x["tier"]: x["count"] for x in (ar.get("tier_resolved_counts") or [])}
    assert tiers.get("strong") == 1
    sp = ar.get("soft_pass_eval") or {}
    assert sp.get("attempted_n") == 1
    assert sp.get("applied_n") == 0
    assert any(x["reason"] == "tier_not_allowed" for x in (sp.get("denied_by_reason") or []))
    cd = ar.get("cooldown_bypass_eval") or {}
    assert cd.get("attempted_n") == 1
    assert cd.get("applied_n") == 0
    assert ar.get("cooldown_bypass_eval_denied_with_planned_r_none_n") == 1
    ec = {x["reason"]: x["count"] for x in (ar.get("entry_rejected_entry_cooldown_bypass_denial") or [])}
    assert ec.get("planned_r_multiple_required_for_bypass") == 1
    cross = ar.get("tier_x_effective_score_bucket") or []
    assert any(x.get("tier") == "strong" and x.get("bucket") == "0.8_0.9" for x in cross)
    assert (ar.get("cooldown_funnel") or {}).get("cooldown_hit_n") == 1
    assert ar.get("tier_resolved_counts_scalar", {}).get("strong") == 1
    _by_s = {(x.get("strategy"), x.get("tier")): x.get("count") for x in (ar.get("tier_resolved_by_strategy") or [])}
    assert _by_s.get(("mean_reversion", "strong")) == 1
    dtab = rep.get("execution_policy_diagnostic_tables") or {}
    assert len(dtab.get("tier_distribution") or []) >= 3
    assert any(
        x.get("denial_reason") == "planned_r_multiple_required_for_bypass" and x.get("count") == 1
        for x in (dtab.get("cooldown_bypass_denied_by_reason") or [])
    )
    assert dtab.get("pre_brain_tradability_guard_by_tier") == []
    _rt = [x for x in (dtab.get("ranked_top_rejects_and_tiers") or []) if x.get("metric") == "tier_distribution_at_tier_resolved"]
    assert any(x.get("tier") == "strong" and x.get("count") == 1 for x in _rt)


@pytest.mark.parametrize("applied", [True, False])
def test_soft_pass_eval_applied_vs_denied_counts(tmp_path: Path, applied: bool):
    log = tmp_path / f"sp_{applied}.jsonl"
    log.write_text(
        json.dumps(
            {
                "event": "execution_policy_activation",
                "ts": "2099-01-01T00:00:00Z",
                "payload": {
                    "phase": "soft_pass_eval",
                    "tier": "top_priority",
                    "applied": applied,
                    "denial_reason": "none" if applied else "score_too_low",
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rep = build_execution_funnel_report(decision_log_path=log, window_hours=24.0, now_ts=2_000_000_000.0)
    sp = (rep.get("execution_policy_activation_rollups") or {}).get("soft_pass_eval") or {}
    assert sp.get("attempted_n") == 1
    assert sp.get("applied_n") == (1 if applied else 0)
    by_tier = (rep.get("execution_policy_activation_rollups") or {}).get("soft_pass_by_tier") or {}
    if applied:
        assert any(x.get("tier") == "top_priority" and x.get("count") == 1 for x in (by_tier.get("applied") or []))
    else:
        assert any(x.get("tier") == "top_priority" and x.get("count") == 1 for x in (by_tier.get("denied") or []))
