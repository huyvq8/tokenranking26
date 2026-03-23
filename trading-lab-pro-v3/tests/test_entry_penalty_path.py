from __future__ import annotations

from core.observability.entry_decision_path import append_penalty, finalize_entry_penalty_path, init_penalty_accumulator
from core.observability.penalty_engine import resolve_gate_mode_and_penalty
from core.portfolio.exploration_quota import count_exploration_open_positions, exploration_quota_allows_new_entry
from core.portfolio.models import Position
from core.strategies.base import StrategySignal


def test_resolve_gate_soft_when_configured():
    pe = {
        "enabled": True,
        "gates": {"ENTRY_WEAK_BODY": {"mode": "soft", "penalty": -0.06}},
    }
    m, d = resolve_gate_mode_and_penalty("ENTRY_WEAK_BODY", pe)
    assert m == "soft"
    assert d == -0.06


def test_resolve_gate_hard_when_disabled():
    pe = {"enabled": False, "gates": {"ENTRY_WEAK_BODY": {"mode": "soft", "penalty": -0.06}}}
    m, d = resolve_gate_mode_and_penalty("ENTRY_WEAK_BODY", pe)
    assert m == "hard"


def test_finalize_rejects_tier_d():
    sig = StrategySignal("X", "trend_following", "long", 0.7, 100.0, 97.0, 110.0, "x", "high_momentum")
    init_penalty_accumulator(sig)
    append_penalty(sig, "ENTRY_WEAK_BODY", -0.2, stage="t")
    append_penalty(sig, "ENTRY_CHASE_TOP", -0.25, stage="t")
    af = {
        "penalty_engine": {
            "enabled": True,
            "tier_b_size_mult": 0.88,
            "tier_c_size_mult": 0.5,
        },
        "exploration_quota": {"tag_tier_c": True},
    }
    out = finalize_entry_penalty_path(sig, base_score=0.55, af_cfg=af)
    assert out["ok"] is False
    assert (out["reject"] or {}).get("reason_code") == "PENALTY_TIER_REJECT"


def test_finalize_tier_b_sets_size_mult():
    sig = StrategySignal("X", "trend_following", "long", 0.7, 100.0, 97.0, 110.0, "x", "high_momentum")
    init_penalty_accumulator(sig)
    append_penalty(sig, "ENTRY_WEAK_BODY", -0.18, stage="t")
    af = {
        "penalty_engine": {
            "enabled": True,
            "tier_b_size_mult": 0.88,
            "tier_c_size_mult": 0.5,
        },
        "exploration_quota": {"tag_tier_c": True},
    }
    out = finalize_entry_penalty_path(sig, base_score=0.72, af_cfg=af)
    assert out["ok"] is True
    assert float(getattr(sig, "penalty_tier_size_mult", 0)) < 1.0


def test_exploration_quota_counts_tagged_positions():
    p = Position(
        portfolio_id=1,
        symbol="BTCUSDT",
        side="long",
        strategy_name="trend_following",
        entry_price=100.0,
        quantity=1.0,
        confidence=0.5,
        thesis_metadata_json='{"exploration_slot": true}',
    )
    assert count_exploration_open_positions([p]) == 1


def test_finalize_disabled_sets_tier_a_trace():
    sig = StrategySignal("X", "trend_following", "long", 0.7, 100.0, 97.0, 110.0, "x", "high_momentum")
    init_penalty_accumulator(sig)
    af = {"penalty_engine": {"enabled": False}}
    out = finalize_entry_penalty_path(sig, base_score=0.7, af_cfg=af)
    assert out["ok"] is True
    tr = getattr(sig, "entry_decision_trace", None)
    assert isinstance(tr, dict)
    assert tr.get("tier") == "A"


def test_exploration_quota_skips_when_disabled():
    sig = StrategySignal("X", "trend_following", "long", 0.7, 100.0, 97.0, 110.0, "x", "high_momentum")
    sig.exploration_quota_tag = True
    ok, rc, msg = exploration_quota_allows_new_entry(
        signal=sig,
        symbol="BTCUSDT",
        open_positions=[],
        equity_usd=10000.0,
        quotes={},
        af_cfg={"exploration_quota": {"enabled": False}},
    )
    assert ok is True
    assert rc == ""
