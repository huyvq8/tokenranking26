from core.risk.candidate_quality import effective_min_candidate_r, load_candidate_quality_config
from core.strategies.base import StrategySignal


def test_effective_min_candidate_r_mean_reversion_override():
    cfg = {
        "min_candidate_r_multiple": 0.8,
        "min_candidate_r_multiple_by_strategy": {"mean_reversion": 1.05},
    }
    sig = StrategySignal(
        symbol="BTC",
        strategy_name="mean_reversion",
        side="long",
        confidence=0.7,
        entry_price=100.0,
        stop_loss=95.0,
        take_profit=110.0,
        rationale="x",
        regime="balanced",
    )
    assert effective_min_candidate_r(sig, cfg) == 1.05


def test_effective_min_candidate_r_fallback_global():
    cfg = load_candidate_quality_config()
    sig = StrategySignal(
        symbol="BTC",
        strategy_name="trend_following",
        side="long",
        confidence=0.7,
        entry_price=100.0,
        stop_loss=95.0,
        take_profit=110.0,
        rationale="x",
        regime="balanced",
    )
    base = float(cfg.get("min_candidate_r_multiple", 0.8) or 0.8)
    assert effective_min_candidate_r(sig, cfg) == base
