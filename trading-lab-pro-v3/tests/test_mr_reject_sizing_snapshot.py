from core.risk.mr_reject_sizing_snapshot import build_mr_reject_sizing_snapshot
from core.strategies.base import StrategySignal


def test_build_mr_reject_sizing_snapshot_long():
    sig = StrategySignal(
        symbol="BTC",
        strategy_name="mean_reversion",
        side="long",
        confidence=0.7,
        entry_price=100.0,
        stop_loss=95.0,
        take_profit=110.0,
        rationale="t",
        regime="balanced",
    )
    snap = build_mr_reject_sizing_snapshot(
        sig,
        available_cash_usd=10_000.0,
        risk_capital_usd=5000.0,
        capital_usd_for_risk_scope=5000.0,
        risk_per_trade_pct=0.01,
    )
    assert snap["mr_reject_sizing_snapshot_version"] == 1
    assert snap["risk_per_trade_pct"] == 0.01
    assert snap["stop_distance_pct"] == 0.05
    assert snap["risk_budget_usd"] == 50.0
    assert snap["estimate_max_from_risk_usd"] == 1000.0
    assert abs(snap["final_notional_pct_of_equity"] - 0.2) < 1e-9
    assert abs(snap["risk_fraction_if_taken"] - 0.01) < 1e-12
