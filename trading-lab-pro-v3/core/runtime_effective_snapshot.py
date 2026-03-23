"""
Single place to summarize what the Worker will use: dashboard_overrides + .env + bot_edge (DB-aware).
Dashboard and docs can import this; logic mirrors core/orchestration/cycle.py bot_edge + risk caps.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import (
    get_dashboard_overrides_path,
    load_dashboard_overrides,
    settings,
    get_effective_kill_switch_enabled,
    get_effective_kill_switch_r_threshold,
    get_effective_single_strategy_mode,
)
from core.portfolio.models import Portfolio, Trade
from core.profit.bot_edge_controller import (
    compute_bot_edge_decision,
    effective_min_signal_score,
    load_bot_edge_config,
)
from core.risk.daily_r import sum_daily_realized_r_from_trades


def _override_origin(key: str) -> str:
    raw = load_dashboard_overrides()
    if key in raw:
        return "dashboard_overrides.json"
    return "default (key not in dashboard_overrides.json)"


def _setting_value_for_table(v: Any) -> str:
    """Arrow/Streamlit requires homogeneous column types; stringify display values."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def compute_runtime_effective_snapshot(
    db: Session,
    *,
    portfolio_name: str = "Paper Portfolio",
) -> dict[str, Any]:
    portfolio = db.scalar(select(Portfolio).where(Portfolio.name == portfolio_name))
    pid = int(portfolio.id) if portfolio else 0
    today_start = datetime.combine(date.today(), time.min)
    today_end = today_start + timedelta(days=1)
    closed_today: list[Trade] = []
    daily_realized_usd = 0.0
    daily_r: float | None = None
    if portfolio:
        closed_today = list(
            db.scalars(
                select(Trade).where(
                    Trade.portfolio_id == portfolio.id,
                    Trade.action == "close",
                    Trade.created_at >= today_start,
                    Trade.created_at < today_end,
                )
            )
        )
        daily_realized_usd = round(sum(float(t.pnl_usd or 0) for t in closed_today), 2)
        daily_r = sum_daily_realized_r_from_trades(closed_today)

    risk_cap = float(getattr(portfolio, "capital_usd", None) or settings.default_capital_usd or 0.0)
    bot_edge_cfg = load_bot_edge_config()
    bot_edge = compute_bot_edge_decision(
        db,
        pid or 0,
        quotes={},
        daily_realized_r=daily_r,
        daily_realized_pnl_usd=daily_realized_usd,
        risk_capital_usd=max(risk_cap, 1.0),
        brain_market_state=None,
    )
    be_on = bool(bot_edge_cfg.get("enabled", True)) and bot_edge.selected_mode != "OFF"
    env_mc = int(settings.max_concurrent_trades)
    be_mc = int(bot_edge.max_concurrent_trades) if be_on else env_mc
    eff_mc = min(env_mc, be_mc) if be_on else env_mc
    mc_origin = (
        f"min(.env MAX_CONCURRENT_TRADES={env_mc}, bot_edge {bot_edge.selected_mode}={be_mc})"
        if be_on
        else f".env MAX_CONCURRENT_TRADES={env_mc} (bot_edge off)"
    )

    single = (get_effective_single_strategy_mode() or "").strip()
    strat_for_min = single if single else "mean_reversion"
    bot_min = effective_min_signal_score(
        bot_edge_cfg,
        selected_mode=bot_edge.selected_mode,
        strategy_name=strat_for_min,
        mode_default_min=float(bot_edge.min_signal_score),
    )

    ov_path = get_dashboard_overrides_path()
    mtime = None
    try:
        if ov_path.exists():
            mtime = datetime.fromtimestamp(ov_path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    except OSError:
        pass

    kill_on = get_effective_kill_switch_enabled()
    kill_thr = float(get_effective_kill_switch_r_threshold())
    max_per_sym = int(getattr(settings, "max_positions_per_symbol", 1) or 1)

    rows: list[dict[str, Any]] = [
        {
            "Setting": "kill_switch_enabled",
            "Value": _setting_value_for_table(kill_on),
            "Origin": _override_origin("kill_switch_enabled"),
        },
        {
            "Setting": "kill_switch_r_threshold",
            "Value": _setting_value_for_table(kill_thr),
            "Origin": _override_origin("kill_switch_r_threshold"),
        },
        {
            "Setting": "single_strategy_mode",
            "Value": _setting_value_for_table(single or "(all strategies)"),
            "Origin": _override_origin("single_strategy"),
        },
        {
            "Setting": "max_concurrent_trades (effective)",
            "Value": _setting_value_for_table(eff_mc),
            "Origin": mc_origin,
        },
        {
            "Setting": "max_concurrent_trades (.env cap)",
            "Value": _setting_value_for_table(env_mc),
            "Origin": ".env / Settings",
        },
        {
            "Setting": "max_positions_per_symbol",
            "Value": _setting_value_for_table(max_per_sym),
            "Origin": ".env / Settings",
        },
        {
            "Setting": "bot_edge_mode",
            "Value": _setting_value_for_table(bot_edge.selected_mode),
            "Origin": "config/bot_edge_modes.v1.json",
        },
        {
            "Setting": "bot_edge_min_score (scoped strategy)",
            "Value": _setting_value_for_table(round(bot_min, 4)),
            "Origin": f"bot_edge + strategy `{strat_for_min}`",
        },
        {
            "Setting": "bot_edge_score",
            "Value": _setting_value_for_table(bot_edge.bot_edge_score),
            "Origin": "computed (rolling PF, regime, daily R)",
        },
        {
            "Setting": "dashboard_overrides.json",
            "Value": _setting_value_for_table(str(ov_path)),
            "Origin": mtime or "mtime unknown",
        },
    ]

    caption = (
        "Worker đọc `dashboard_overrides.json` mỗi cycle (kill switch, single_strategy, Binance). "
        "Dashboard và Worker cùng path: `core.dashboard_overrides_io.DASHBOARD_OVERRIDES_FILE` "
        "(thư mục gốc app `trading-lab-pro-v3/dashboard_overrides.json`). "
        "Bảng trên ghi `mtime` tại thời điểm snapshot được tính; nếu bạn sửa file ngoài dashboard, "
        "Streamlit có thể hiển thị mtime cũ cho đến khi rerun. "
        "Bot edge chọn mode theo PF/R/regime — `max_concurrent` hiệu lực = min(.env, mode). "
        "`max_positions_per_symbol` chỉ từ .env (Binance executor có thể ép tối đa 1/symbol)."
    )

    return {
        "table_rows": rows,
        "caption": caption,
        "max_concurrent_trades_effective": eff_mc,
        "bot_edge": bot_edge,
        "daily_realized_r": daily_r,
    }
