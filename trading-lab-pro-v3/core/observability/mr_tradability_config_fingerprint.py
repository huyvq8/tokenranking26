"""
Effective config snapshot + short hash for MR tradability comparisons (before/after config changes).

Read-only; never mutates config files.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_effective_single_strategy_mode
from core.portfolio.models import Portfolio, Trade
from core.profit.bot_edge_controller import compute_bot_edge_decision, load_bot_edge_config
from core.profit.profit_config_resolve import load_profit_config_resolved
from core.risk.adaptive_reentry_gate import load_adaptive_reentry_config
from core.risk.daily_r import sum_daily_realized_r_from_trades


def build_mr_tradability_config_fingerprint(
    *,
    bot_edge_decision: Any,
    bot_edge_config_flat: dict[str, Any],
    profit_cfg: dict[str, Any],
    single_strategy_mode: str | None,
    adaptive_reentry_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Snapshot from already-resolved cycle objects (Worker ``run()`` after ``compute_bot_edge_decision``).
    """
    arc = adaptive_reentry_cfg if adaptive_reentry_cfg is not None else load_adaptive_reentry_config()
    modes = bot_edge_config_flat.get("modes") or {}
    def_block = modes.get("DEFENSIVE")
    if not isinstance(def_block, dict):
        def_block = {}
    try:
        defensive_rm = float(def_block.get("risk_multiplier", 0) or 0)
    except (TypeError, ValueError):
        defensive_rm = 0.0

    sizing = (profit_cfg.get("sizing") or {})
    clamp = sizing.get("tradable_floor_clamp_when_viable") or {}
    mr_ad = arc.get("mean_reversion_adaptive") or {}
    if not isinstance(mr_ad, dict):
        mr_ad = {}
    strict_by = arc.get("strict_min_signal_score_by_strategy") or {}
    if not isinstance(strict_by, dict):
        strict_by = {}
    try:
        strict_mr = strict_by.get("mean_reversion")
        strict_mr_f = float(strict_mr) if strict_mr is not None else None
    except (TypeError, ValueError):
        strict_mr_f = None
    tgt = mr_ad.get("target_cooldown_seconds")
    try:
        tgt_i = int(tgt) if tgt is not None else None
    except (TypeError, ValueError):
        tgt_i = None

    out: dict[str, Any] = {
        "schema_version": 1,
        "bot_edge_selected_mode": str(getattr(bot_edge_decision, "selected_mode", "") or ""),
        "risk_multiplier_applied": round(float(getattr(bot_edge_decision, "risk_multiplier", 1.0) or 1.0), 4),
        "defensive_risk_multiplier_config": round(defensive_rm, 4) if defensive_rm > 0 else None,
        "single_strategy_mode": (single_strategy_mode or "").strip() or None,
        "tradable_floor_clamp_enabled": bool(clamp.get("enabled", False)),
        "mr_adaptive_target_cooldown_seconds": tgt_i,
        "strict_min_signal_score_mean_reversion": strict_mr_f,
    }
    canonical = json.dumps(out, sort_keys=True, default=str)
    out["fingerprint_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return out


def build_mr_tradability_config_fingerprint_for_report(
    db: Session,
    *,
    portfolio_name: str = "Paper Portfolio",
    brain_market_state: str | None = None,
) -> dict[str, Any] | None:
    """
    Reconstruct fingerprint for dashboard/report (no Worker cycle context).
    Uses today's closed trades for daily R and portfolio capital for risk_capital.
    """
    portfolio = db.scalar(select(Portfolio).where(Portfolio.name == portfolio_name))
    if not portfolio:
        return None
    pid = int(portfolio.id)
    today_start = datetime.combine(date.today(), time.min)
    today_end = today_start + timedelta(days=1)
    closed_today = list(
        db.scalars(
            select(Trade).where(
                Trade.portfolio_id == pid,
                Trade.action == "close",
                Trade.created_at >= today_start,
                Trade.created_at < today_end,
            )
        )
    )
    daily_r = sum_daily_realized_r_from_trades(closed_today)
    daily_usd = round(sum(float(t.pnl_usd or 0) for t in closed_today), 2)
    risk_cap = float(getattr(portfolio, "capital_usd", None) or 0.0) or 1.0

    bot_edge_cfg = load_bot_edge_config()
    bot_edge = compute_bot_edge_decision(
        db,
        pid,
        quotes={},
        daily_realized_r=daily_r,
        daily_realized_pnl_usd=daily_usd,
        risk_capital_usd=max(risk_cap, 1.0),
        brain_market_state=brain_market_state,
    )
    profit_cfg = load_profit_config_resolved()
    single = get_effective_single_strategy_mode()
    return build_mr_tradability_config_fingerprint(
        bot_edge_decision=bot_edge,
        bot_edge_config_flat=bot_edge_cfg,
        profit_cfg=profit_cfg,
        single_strategy_mode=single,
    )
