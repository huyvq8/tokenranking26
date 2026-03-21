"""
Counterfactual sizing tại thời điểm reject MR (trước volatility guard / risk engine).
Đồng bộ logic với block pre-size trong cycle.py.
"""
from __future__ import annotations

from typing import Any

from core.config import settings
from core.portfolio.capital_split import CapitalSplitManager, normalize_bucket
from core.risk.engine import effective_risk_capital_usd
from core.risk.quick_sizing import estimate_max_size_usd_from_risk
from core.strategies.base import StrategySignal


def resolve_pre_volatility_sizing_context(
    *,
    portfolio: Any,
    execution: Any,
    profit_cfg: dict[str, Any],
    cs_mgr: CapitalSplitManager,
    profile: Any | None,
    signal: StrategySignal,
    risk_capital_usd: float,
) -> tuple[float, float, float]:
    """(available_cash_usd, capital_usd_for_risk_scope, risk_per_trade_pct) — giống cycle trước vol guard."""
    available_cash = float(getattr(portfolio, "cash_usd", 0) or 0)
    if hasattr(execution, "get_available_balance_usd"):
        try:
            binance_bal = execution.get_available_balance_usd()
            if binance_bal is not None and binance_bal >= 0:
                available_cash = float(binance_bal)
        except Exception:
            pass

    override_risk_pct: float | None = None
    sizing = (profit_cfg or {}).get("sizing") or {}
    if "base_risk_pct" in sizing:
        try:
            override_risk_pct = float(sizing["base_risk_pct"])
        except (TypeError, ValueError):
            pass
    if cs_mgr.enabled and normalize_bucket(getattr(signal, "capital_bucket", None)) == "fast":
        override_risk_pct = cs_mgr.default_risk_pct_fast()
    if profile and getattr(profile, "risk_profile", None) and "risk_per_trade_pct" in profile.risk_profile:
        try:
            override_risk_pct = float(profile.risk_profile["risk_per_trade_pct"]) / 100.0
        except (TypeError, ValueError):
            pass

    if cs_mgr.enabled:
        if normalize_bucket(getattr(signal, "capital_bucket", None)) == "fast":
            cap_quick = float(cs_mgr.fast_capital_usd())
        else:
            cap_quick = float(cs_mgr.core_capital_usd())
    else:
        cap_quick = float(risk_capital_usd)

    rp_quick = (
        float(override_risk_pct)
        if override_risk_pct is not None and 0 < float(override_risk_pct) < 1
        else float(getattr(settings, "default_risk_pct", 0.01) or 0.01)
    )
    return available_cash, cap_quick, rp_quick


def build_mr_reject_sizing_snapshot(
    signal: StrategySignal,
    *,
    available_cash_usd: float,
    risk_capital_usd: float,
    capital_usd_for_risk_scope: float,
    risk_per_trade_pct: float,
) -> dict[str, Any]:
    """
    Ước lượng notional / risk_fraction như thể lệnh được vào với cùng rule pre-volatility.
    `risk_capital_usd` dùng làm mẫu số % notional (đồng nhất với cycle khi log final_notional_pct_of_equity).
    """
    entry = float(signal.entry_price or 0)
    stop = float(signal.stop_loss or 0)
    stop_dist = abs(entry - stop) / max(entry, 1e-9)
    est_notional = estimate_max_size_usd_from_risk(
        signal,
        available_cash=float(available_cash_usd),
        capital_usd_for_risk=float(capital_usd_for_risk_scope),
        risk_pct=float(risk_per_trade_pct),
    )
    denom = max(float(risk_capital_usd), 1e-9)
    cap_eff = float(effective_risk_capital_usd(capital_usd_for_risk_scope))
    risk_budget_usd = cap_eff * float(risk_per_trade_pct)
    notional_pct = float(est_notional) / denom
    risk_fraction = notional_pct * stop_dist
    return {
        "mr_reject_sizing_snapshot_version": 1,
        "available_cash_usd": round(float(available_cash_usd), 4),
        "risk_capital_usd": round(denom, 4),
        "capital_usd_for_risk_scope": round(float(capital_usd_for_risk_scope), 4),
        "risk_per_trade_pct": round(float(risk_per_trade_pct), 6),
        "stop_distance_pct": round(float(stop_dist), 6),
        "estimate_max_from_risk_usd": round(float(est_notional), 4),
        "risk_budget_usd": round(float(risk_budget_usd), 4),
        "final_notional_pct_of_equity": round(float(notional_pct), 6),
        "risk_fraction_if_taken": round(float(risk_fraction), 6),
    }
