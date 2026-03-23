from __future__ import annotations

import json
import time
from pathlib import Path
import pytest

from core.execution import execution_policy as ep
from core.strategies.base import StrategySignal


def _sig(*, conf: float = 0.5, quality: float | None = None, symbol: str = "BTCUSDT", strat: str = "mean_reversion"):
    s = StrategySignal(
        symbol=symbol,
        strategy_name=strat,
        side="long",
        confidence=conf,
        entry_price=1.0,
        stop_loss=0.9,
        take_profit=1.1,
        rationale="",
        regime="balanced",
    )
    if quality is not None:
        s.quality_score = quality
    return s


def test_strong_via_effective_signal_score(monkeypatch):
    pol = {
        "enabled": True,
        "tier_thresholds": {
            "strong_min_confidence": 0.99,
            "strong_min_effective_signal_score": 0.75,
        },
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)
    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        lambda path=None: None,
    )
    tier, tr = ep.resolve_execution_priority_tier_with_trace(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        signal=_sig(conf=0.5, quality=0.76),
    )
    assert tier == "strong"
    assert tr["strong_pass_via_effective_signal_score"] is True
    assert tr["strong_pass_via_confidence"] is False
    assert "score_below_strong_threshold" not in (tr.get("strong_denied_reasons") or [])


def test_strong_denied_when_score_gate_disabled_and_low_confidence(monkeypatch):
    pol = {
        "enabled": True,
        "tier_thresholds": {"strong_min_confidence": 0.9, "strong_min_effective_signal_score": 0.0},
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)
    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        lambda path=None: None,
    )
    tier, tr = ep.resolve_execution_priority_tier_with_trace(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        signal=_sig(conf=0.5, quality=0.99),
    )
    assert tier == "normal"
    assert "confidence_below_strong_threshold" in (tr.get("strong_denied_reasons") or [])


def test_strategy_specific_strong_thresholds(monkeypatch):
    pol = {
        "enabled": True,
        "tier_thresholds": {
            "strong_min_confidence": 0.99,
            "strong_min_effective_signal_score": 0.9,
            "strong": {
                "global_min_confidence": 0.99,
                "global_min_effective_signal_score": 0.9,
                "by_strategy": {
                    "mean_reversion": {"min_effective_signal_score": 0.71},
                    "trend_following": {"min_effective_signal_score": 0.81},
                },
            },
        },
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)
    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        lambda path=None: None,
    )
    t_mr, tr_mr = ep.resolve_execution_priority_tier_with_trace(
        symbol="X",
        strategy_name="mean_reversion",
        signal=_sig(conf=0.1, quality=0.72),
    )
    t_tr, tr_tr = ep.resolve_execution_priority_tier_with_trace(
        symbol="X",
        strategy_name="trend_following",
        signal=_sig(conf=0.1, quality=0.72),
    )
    assert t_mr == "strong"
    assert float(tr_mr["strong_min_effective_signal_score_used"]) == pytest.approx(0.71)
    assert t_tr == "normal"
    assert float(tr_tr["strong_min_effective_signal_score_used"]) == pytest.approx(0.81)


def test_top_priority_advisory_full_match(monkeypatch):
    pol = {"enabled": True, "tier_thresholds": {"top_priority_min_advisory_score": 0.5}}
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)

    def _adv():
        return {
            "persisted_at_unix": time.time(),
            "advisory_best_candidate": {
                "symbol": "BTCUSDT",
                "strategy": "mean_reversion",
                "final_opportunity_score": 0.9,
                "chosen_from_list": "execution_scope_top",
            },
        }

    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        _adv,
    )
    tier, tr = ep.resolve_execution_priority_tier_with_trace(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        signal=_sig(conf=0.1),
    )
    assert tier == "top_priority"
    assert tr["advisory_match_kind"] == "symbol_and_strategy"
    assert tr.get("top_priority_denied_reason") is None


def test_top_priority_blocked_when_advisory_stale(monkeypatch, tmp_path: Path):
    pol = {
        "enabled": True,
        "tier_thresholds": {
            "top_priority_min_advisory_score": 0.5,
            "top_priority": {"advisory_max_age_seconds": 60},
        },
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)

    old_ts = time.time() - 3600.0

    def _adv():
        return {
            "persisted_at_unix": old_ts,
            "advisory_best_candidate": {
                "symbol": "BTCUSDT",
                "strategy": "mean_reversion",
                "final_opportunity_score": 0.99,
            },
        }

    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        _adv,
    )
    tier, tr = ep.resolve_execution_priority_tier_with_trace(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        signal=_sig(conf=0.99),
    )
    assert tier == "strong"
    assert tr["top_priority_denied_reason"] == "advisory_stale"
    assert tr["advisory_stale"] is True


def test_symbol_only_fallback_top_priority(monkeypatch):
    pol = {
        "enabled": True,
        "tier_thresholds": {
            "top_priority_min_advisory_score": 0.5,
            "top_priority": {
                "min_advisory_score": 0.99,
                "allow_symbol_only_fallback": True,
                "symbol_only_min_effective_signal_score": 0.7,
                "symbol_only_min_opportunity_score": 0.8,
            },
        },
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)

    def _adv():
        return {
            "persisted_at_unix": time.time(),
            "advisory_best_candidate": {
                "symbol": "BTCUSDT",
                "strategy": "trend_following",
                "final_opportunity_score": 0.85,
            },
        }

    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        _adv,
    )
    tier, tr = ep.resolve_execution_priority_tier_with_trace(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        signal=_sig(conf=0.5, quality=0.75),
    )
    assert tier == "top_priority"
    assert tr.get("symbol_only_fallback_applied") is True
    assert tr["advisory_match_kind"] == "matched_by_symbol_only"


def test_advisory_score_below_top_threshold_reason(monkeypatch):
    pol = {"enabled": True, "tier_thresholds": {"top_priority_min_advisory_score": 0.95}}
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)

    def _adv():
        return {
            "persisted_at_unix": time.time(),
            "advisory_best_candidate": {
                "symbol": "BTCUSDT",
                "strategy": "mean_reversion",
                "final_opportunity_score": 0.5,
            },
        }

    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        _adv,
    )
    tier, tr = ep.resolve_execution_priority_tier_with_trace(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        signal=_sig(conf=0.99),
    )
    assert tier == "strong"
    assert tr["top_priority_denied_reason"] == "advisory_score_below_top_threshold"


def test_backward_compat_legacy_keys_only(monkeypatch):
    pol = {
        "enabled": True,
        "tier_thresholds": {
            "strong_min_confidence": 0.5,
            "strong_min_effective_signal_score": 0.0,
            "top_priority_min_advisory_score": 0.99,
        },
    }
    monkeypatch.setattr(ep, "load_execution_policy", lambda: pol)
    monkeypatch.setattr(
        "core.system_v10.advisory_router.read_last_advisory_decision",
        lambda path=None: None,
    )
    tier, tr = ep.resolve_execution_priority_tier_with_trace(
        symbol="BTCUSDT",
        strategy_name="mean_reversion",
        signal=_sig(conf=0.6),
    )
    assert tier == "strong"
    assert float(tr["strong_min_confidence_used"]) == pytest.approx(0.5)


def test_funnel_report_ingests_tier_resolver_eval(tmp_path: Path):
    from core.observability.execution_funnel_report import build_execution_funnel_report

    log = tmp_path / "tr.jsonl"
    log.write_text(
        json.dumps(
            {
                "event": "execution_policy_activation",
                "ts": "2099-01-01T00:00:00Z",
                "symbol": "BTCUSDT",
                "strategy_name": "mean_reversion",
                "payload": {
                    "phase": "tier_resolver_eval",
                    "resolved_tier": "strong",
                    "score_bucket": "0.70_0.80",
                    "confidence_bucket": "gte_0.75",
                    "advisory_match_kind": "none",
                    "tier_resolver_denied_reason": None,
                    "top_priority_denied_reason": "advisory_not_matched",
                    "strong_denied_reasons": [],
                    "has_quality_score": True,
                    "funnel_advisory_candidates_seen_n": 1,
                    "funnel_advisory_best_matched_signal_n": 0,
                    "funnel_advisory_best_score_pass_n": 0,
                    "funnel_top_priority_assigned_n": 0,
                    "funnel_strong_eval_seen": True,
                    "funnel_strong_assigned_n": 1,
                    "funnel_strong_score_pass_n": 1,
                    "funnel_strong_confidence_pass_n": 0,
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rep = build_execution_funnel_report(decision_log_path=log, window_hours=24.0, now_ts=2_000_000_000.0)
    trd = (rep.get("execution_policy_activation_rollups") or {}).get("tier_resolver_diagnostics") or {}
    assert (trd.get("tier_resolver_input_coverage") or {}).get("events_n") == 1
    assert any(x.get("tier") == "strong" for x in (trd.get("by_resolved_tier") or []))


def test_resolve_execution_priority_tier_wrapper_returns_string_only(monkeypatch):
    monkeypatch.setattr(ep, "load_execution_policy", lambda: {"enabled": False})
    assert ep.resolve_execution_priority_tier(symbol="X", strategy_name="y", signal=_sig()) == "normal"
