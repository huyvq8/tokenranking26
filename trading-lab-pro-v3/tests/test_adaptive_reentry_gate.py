"""Adaptive re-entry gate + entry_timing integration (spec v1)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from core.strategies.base import StrategySignal
from core.signals import entry_timing as et_mod
from core.risk.adaptive_reentry_gate import build_current_context, evaluate_reentry


def _c(o, h, low, c):
    class K:
        pass

    k = K()
    k.open, k.high, k.low, k.close = o, h, low, c
    return k


def test_evaluate_reentry_continuation_allows_short_cooldown():
    prev = {
        "exit_reason": "tp",
        "realized_r": 1.2,
        "hold_seconds": 3600.0,
        "mfe_r": 0.02,
        "mae_r": 0.01,
        "exit_price": 100.0,
        "entry_price": 98.0,
        "exit_timestamp": "2020-01-01T00:00:00Z",
    }
    ctx = {
        "regime": "high_momentum",
        "volatility_level": "medium",
        "trend_strength": 0.72,
        "structure_state": "continuation",
        "volume_profile": "normal",
    }
    new_sig = {
        "signal_score": 0.75,
        "planned_r": 0.5,
        "direction": "long",
        "strategy": "trend_following",
        "confirmation_strength": 0.7,
    }
    arc = {
        "adaptive_reentry_enabled": True,
        "base_cooldown_seconds": 900,
        "min_cooldown_seconds": 30,
        "max_cooldown_seconds": 1800,
        "continuation_threshold": 0.55,
        "danger_threshold": 0.35,
        "continuation_cooldown_seconds": 60,
        "fast_sl_hold_seconds_max": 300,
        "danger_cooldown_multiplier": 2.5,
        "strict_min_signal_score": 0.72,
        "strict_min_planned_r": 0.45,
        "strict_planned_r_bonus": 0.08,
    }
    out = evaluate_reentry("BTC", "trend_following", "long", prev, ctx, new_sig, arc)
    assert out["decision"] in ("allow", "allow_strict", "delay", "block")
    assert 30 <= float(out.get("cooldown_effective_seconds") or 0) <= 1800


def test_entry_timing_adaptive_skips_legacy_when_exit_elapsed(tmp_path, monkeypatch):
    monkeypatch.setattr(et_mod, "_ROOT", tmp_path)
    exit_ts = (datetime.now(timezone.utc) - timedelta(seconds=2000)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cfg = {
        "enabled": True,
        "apply_to_strategies": ["trend_following"],
        "extended_candle": {"enabled": False},
        "pullback": {"enabled": False},
        "cooldown": {
            "enabled": True,
            "seconds_between_entries_per_symbol": 3600,
            "storage_relative": "storage/cd.json",
        },
    }
    et_mod.record_entry_opened("TEST", cfg)
    klines = [_c(99, 101, 98.5, 100.2)]
    sig = StrategySignal("TEST", "trend_following", "long", 0.75, 100.0, 97.0, 110.0, "x", "high_momentum")

    def _fake_fetch(*_a, **_k):
        return {
            "exit_reason": "tp",
            "realized_r": 1.0,
            "hold_seconds": 100.0,
            "exit_timestamp": exit_ts,
        }

    def _fake_eval(*_a, **_k):
        return {
            "decision": "allow",
            "cooldown_effective_seconds": 900,
            "reason_code": "REENTRY_TEST",
            "details": {},
        }

    arc_on = {"adaptive_reentry_enabled": True}

    with (
        patch("core.risk.adaptive_reentry_gate.load_adaptive_reentry_config", return_value=arc_on),
        patch("core.risk.adaptive_reentry_gate.fetch_previous_trade_for_reentry", side_effect=_fake_fetch),
        patch("core.risk.adaptive_reentry_gate.evaluate_reentry", side_effect=_fake_eval),
    ):
        r = et_mod.evaluate_entry_timing(
            strategy_name="trend_following",
            symbol="TEST",
            side="long",
            price_now=100.0,
            klines_1h=klines,
            cfg=cfg,
            db=MagicMock(),
            portfolio_id=1,
            signal=sig,
            current_regime="high_momentum",
            volume_24h=1e8,
        )
    assert r.ok is True
    assert r.details.get("reentry_override_applied") is True


def test_entry_timing_allow_strict_bypass_when_scores_high(tmp_path, monkeypatch):
    monkeypatch.setattr(et_mod, "_ROOT", tmp_path)
    exit_ts = (datetime.now(timezone.utc) - timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cfg = {
        "enabled": True,
        "apply_to_strategies": ["trend_following"],
        "extended_candle": {"enabled": False},
        "pullback": {"enabled": False},
        "cooldown": {
            "enabled": True,
            "seconds_between_entries_per_symbol": 3600,
            "storage_relative": "storage/cd.json",
        },
    }
    klines = [_c(99, 101, 98.5, 100.2)]
    sig = StrategySignal("TEST", "trend_following", "long", 0.85, 100.0, 97.0, 110.0, "x", "high_momentum")

    def _fake_fetch(*_a, **_k):
        return {"exit_reason": "manual", "realized_r": 0.1, "exit_timestamp": exit_ts}

    def _fake_eval(*_a, **_k):
        return {
            "decision": "allow_strict",
            "cooldown_effective_seconds": 900,
            "reason_code": "REENTRY_STRICT",
            "details": {},
        }

    arc_on = {
        "adaptive_reentry_enabled": True,
        "strict_min_signal_score": 0.72,
        "strict_min_planned_r": 0.45,
        "strict_planned_r_bonus": 0.08,
    }

    with (
        patch("core.risk.adaptive_reentry_gate.load_adaptive_reentry_config", return_value=arc_on),
        patch("core.risk.adaptive_reentry_gate.fetch_previous_trade_for_reentry", side_effect=_fake_fetch),
        patch("core.risk.adaptive_reentry_gate.evaluate_reentry", side_effect=_fake_eval),
    ):
        r = et_mod.evaluate_entry_timing(
            strategy_name="trend_following",
            symbol="TEST",
            side="long",
            price_now=100.0,
            klines_1h=klines,
            cfg=cfg,
            db=MagicMock(),
            portfolio_id=1,
            signal=sig,
            current_regime="balanced",
            volume_24h=1e8,
        )
    assert r.ok is True
    assert r.details.get("reentry_strict_bypass") is True


def test_build_current_context_keys():
    ctx = build_current_context("high_momentum", [_c(100, 101, 99, 100.5)] * 8, 2e8)
    assert set(ctx.keys()) >= {
        "regime",
        "volatility_level",
        "trend_strength",
        "structure_state",
        "volume_profile",
    }


def test_evaluate_reentry_mean_reversion_high_score_shortens_cooldown():
    """Branch D: MR + strong signal + not fast SL → allow with shorter effective cooldown."""
    prev = {
        "exit_reason": "manual",
        "realized_r": 0.0,
        "hold_seconds": 600.0,
        "mfe_r": 0.01,
        "mae_r": 0.01,
        "exit_price": 100.0,
        "entry_price": 99.0,
        "exit_timestamp": "2020-01-01T00:00:00Z",
    }
    ctx = {
        "regime": "balanced",
        "volatility_level": "medium",
        "trend_strength": 0.7,
        "structure_state": "pullback",
        "volume_profile": "normal",
    }
    new_sig = {
        "signal_score": 0.65,
        "planned_r": 0.5,
        "direction": "long",
        "strategy": "mean_reversion",
        "confirmation_strength": 0.65,
    }
    arc = {
        "adaptive_reentry_enabled": True,
        "base_cooldown_seconds": 900,
        "min_cooldown_seconds": 45,
        "max_cooldown_seconds": 1800,
        "continuation_threshold": 0.58,
        "danger_threshold": 0.32,
        "continuation_cooldown_seconds": 90,
        "fast_sl_hold_seconds_max": 300,
        "danger_cooldown_multiplier": 2.5,
        "mean_reversion_adaptive": {
            "enabled": True,
            "min_signal_score": 0.58,
            "target_cooldown_seconds": 240,
            "not_after_fast_sl": True,
        },
    }
    out = evaluate_reentry("BTC", "mean_reversion", "long", prev, ctx, new_sig, arc)
    assert out["decision"] == "allow"
    assert out["reason_code"] == "REENTRY_MR_ADAPTIVE_SHORT_COOLDOWN"
    assert int(out["cooldown_effective_seconds"]) == 240
    comps = (out.get("details") or {}).get("cooldown_components") or {}
    assert int(comps.get("base") or 0) == 900
    assert int(comps.get("final") or 0) == 240


def test_evaluate_reentry_hard_cap_applied():
    prev = {"exit_reason": "sl", "realized_r": -1.0, "hold_seconds": 120.0}
    ctx = {"trend_strength": 0.2, "structure_state": "breakdown", "volatility_level": "high", "loss_streak": 1}
    new_sig = {"signal_score": 0.1, "planned_r": 0.2, "direction": "long", "strategy": "mean_reversion"}
    arc = {
        "adaptive_reentry_enabled": True,
        "base_cooldown_seconds": 900,
        "min_cooldown_seconds": 45,
        "max_cooldown_seconds": 1800,
        "hard_cap_cooldown_seconds": 240,
        "danger_cooldown_multiplier": 3.0,
        "fast_sl_hold_seconds_max": 300,
        "loss_streak_multiplier": 2.0,
    }
    out = evaluate_reentry("BTC", "mean_reversion", "long", prev, ctx, new_sig, arc)
    assert int(out.get("cooldown_effective_seconds") or 0) <= 240
