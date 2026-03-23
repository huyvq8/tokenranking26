"""
Adaptive re-entry gate (v1): context-aware cooldown after last exit vs fixed ENTRY_COOLDOWN.
Spec: docs/v9/adaptive_reentry_gate_v_1.md
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

_ROOT = Path(__file__).resolve().parent.parent.parent
_CFG_PATH = _ROOT / "config" / "adaptive_reentry.v1.json"


def load_adaptive_reentry_config() -> dict[str, Any]:
    if not _CFG_PATH.exists():
        return {"version": 1, "adaptive_reentry_enabled": False}
    try:
        raw = json.loads(_CFG_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {"adaptive_reentry_enabled": False}
    except Exception:
        return {"adaptive_reentry_enabled": False}


def _parse_exit_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        x = s.strip()
        if x.endswith("Z"):
            x = x[:-1] + "+00:00"
        dt = datetime.fromisoformat(x.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _map_exit_reason(close_source: str | None, note: str | None, pnl_usd: float) -> str:
    cs = (close_source or "").lower()
    nt = (note or "").lower()
    if "tp" in cs or "take_profit" in nt or "tp hit" in nt:
        return "tp"
    if "sl" in cs or "stop" in cs or "sl hit" in nt:
        return "sl"
    if "be" in cs or "breakeven" in nt:
        return "be"
    if "proactive" in cs or "proactive" in nt:
        return "proactive_exit"
    if "manual" in cs or "manual" in nt:
        return "manual"
    if pnl_usd > 1e-6:
        return "tp"
    if pnl_usd < -1e-6:
        return "sl"
    return "manual"


def _ohlc_bar(c: Any) -> tuple[float, float, float, float]:
    if hasattr(c, "open"):
        return float(c.open), float(c.high), float(c.low), float(c.close)
    return float(c[1]), float(c[2]), float(c[3]), float(c[4])


def build_current_context(
    regime: str | None,
    klines_1h: list,
    volume_24h: float | None,
) -> dict[str, Any]:
    reg = (regime or "balanced").strip().lower()
    vol_24 = float(volume_24h or 0) or 0.0
    trend_strength = 0.5
    volatility_level = "medium"
    structure_state = "pullback"
    if len(klines_1h) >= 6:
        o0, _, _, c0 = _ohlc_bar(klines_1h[-6])
        _, _, _, c1 = _ohlc_bar(klines_1h[-1])
        base = max(abs(c0), 1e-12)
        chg = (c1 - c0) / base
        trend_strength = max(0.0, min(1.0, 0.5 + chg * 12.0))
    if len(klines_1h) >= 2:
        _, h, low, cl = _ohlc_bar(klines_1h[-1])
        rng = max(h - low, 1e-12)
        rp = rng / max(cl, 1e-12)
        if rp >= 0.045:
            volatility_level = "high"
        elif rp < 0.015:
            volatility_level = "low"
        o, _, _, c = _ohlc_bar(klines_1h[-1])
        if c > o and trend_strength > 0.55:
            structure_state = "continuation"
        elif c < o and trend_strength < 0.45:
            structure_state = "breakdown"
        else:
            structure_state = "pullback"
    vol_profile = "normal"
    if vol_24 > 5e8:
        vol_profile = "heavy"
    elif vol_24 < 5e7:
        vol_profile = "light"
    return {
        "regime": reg,
        "volatility_level": volatility_level,
        "trend_strength": round(trend_strength, 4),
        "structure_state": structure_state,
        "volume_profile": vol_profile,
    }


def build_new_signal_dict(signal: Any, planned_r: float | None) -> dict[str, Any]:
    from core.profit.bot_edge_controller import effective_signal_score

    sc = effective_signal_score(signal)
    return {
        "signal_score": float(sc),
        "planned_r": float(planned_r) if planned_r is not None else None,
        "direction": (getattr(signal, "side", None) or "long").lower(),
        "strategy": (getattr(signal, "strategy_name", None) or "").strip(),
        "confirmation_strength": float(getattr(signal, "confidence", 0) or 0),
    }


def fetch_previous_trade_for_reentry(
    db: Session,
    portfolio_id: int,
    symbol: str,
    strategy: str,
) -> dict[str, Any] | None:
    from core.portfolio.models import Trade
    from core.journal.models import JournalEntry

    sym = (symbol or "").strip().upper()
    strat = (strategy or "").strip()
    close_t = db.scalar(
        select(Trade)
        .where(
            Trade.portfolio_id == portfolio_id,
            Trade.symbol == sym,
            Trade.strategy_name == strat,
            Trade.action == "close",
        )
        .order_by(Trade.created_at.desc())
        .limit(1)
    )
    if not close_t:
        return None
    open_t = None
    if close_t.position_id:
        open_t = db.scalar(
            select(Trade).where(
                Trade.position_id == close_t.position_id,
                Trade.action == "open",
            ).limit(1)
        )
    entry_price = float(open_t.price) if open_t and open_t.price else None
    exit_price = float(close_t.price) if close_t.price else 0.0
    hold_seconds = None
    if open_t and close_t.created_at and open_t.created_at:
        hold_seconds = max(0.0, (close_t.created_at - open_t.created_at).total_seconds())
    realized_r = float(close_t.realized_r_multiple) if close_t.realized_r_multiple is not None else None
    pnl = float(close_t.pnl_usd or 0)
    exit_reason = _map_exit_reason(close_t.close_source, close_t.note, pnl)
    mfe_r = mae_r = None
    try:
        je = db.scalar(select(JournalEntry).where(JournalEntry.trade_id == close_t.id).limit(1))
        if je:
            if je.mfe_pct is not None:
                mfe_r = float(je.mfe_pct) / 100.0
            if je.mae_pct is not None:
                mae_r = float(je.mae_pct) / 100.0
    except Exception:
        pass
    ts = close_t.created_at
    exit_ts = None
    if ts:
        if ts.tzinfo is None:
            tsu = ts.replace(tzinfo=timezone.utc)
        else:
            tsu = ts.astimezone(timezone.utc)
        exit_ts = tsu.strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "exit_reason": exit_reason,
        "realized_r": realized_r,
        "hold_seconds": hold_seconds,
        "mfe_r": mfe_r,
        "mae_r": mae_r,
        "exit_price": exit_price,
        "entry_price": entry_price,
        "exit_timestamp": exit_ts,
    }


def evaluate_reentry(
    symbol: str,
    strategy: str,
    side: str,
    previous_trade: dict[str, Any],
    current_context: dict[str, Any],
    new_signal: dict[str, Any],
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Returns decision + effective cooldown seconds + reason_code + details (spec §5).
    """
    cfg = cfg if cfg is not None else load_adaptive_reentry_config()
    base = float(cfg.get("base_cooldown_seconds", 900) or 900)
    min_cd = float(cfg.get("min_cooldown_seconds", 30) or 30)
    max_cd = float(cfg.get("max_cooldown_seconds", 1800) or 1800)
    hard_cap_cd = float(cfg.get("hard_cap_cooldown_seconds", 240) or 240)
    cont_thr = float(cfg.get("continuation_threshold", 0.6) or 0.6)
    danger_thr = float(cfg.get("danger_threshold", 0.3) or 0.3)
    cont_cd = float(cfg.get("continuation_cooldown_seconds", 90) or 90)
    fast_sl_max = float(cfg.get("fast_sl_hold_seconds_max", 300) or 300)
    danger_mult = float(cfg.get("danger_cooldown_multiplier", 2.5) or 2.5)
    vol_spike = float(cfg.get("volatility_spike_range_pct", 0.045) or 0.045)

    strat = (strategy or "").strip()
    sl_mults = cfg.get("strategy_sl_cooldown_mult") or {}
    cont_mults = cfg.get("strategy_continuation_cooldown_mult") or {}
    sl_m = float(sl_mults.get(strat, 1.0) or 1.0)
    cont_m = float(cont_mults.get(strat, 1.0) or 1.0)

    exit_reason = str(previous_trade.get("exit_reason") or "manual")
    realized_r = previous_trade.get("realized_r")
    hold_s = previous_trade.get("hold_seconds")
    mae_r = previous_trade.get("mae_r")
    trend = float(current_context.get("trend_strength") or 0.5)
    struct = str(current_context.get("structure_state") or "pullback")
    vol_lvl = str(current_context.get("volatility_level") or "medium")
    try:
        loss_streak = int(current_context.get("loss_streak") or 0)
    except (TypeError, ValueError):
        loss_streak = 0

    sig_sc = float(new_signal.get("signal_score") or 0)
    planned_r = new_signal.get("planned_r")

    good_exit = exit_reason == "tp" or (isinstance(realized_r, (int, float)) and float(realized_r) >= 0.25)
    fast_sl = exit_reason == "sl" and hold_s is not None and float(hold_s) <= fast_sl_max
    high_mae = isinstance(mae_r, (int, float)) and float(mae_r) >= 0.04
    vol_spike_bad = vol_lvl == "high"
    weak_sig = sig_sc < danger_thr + 0.15

    risk_level = "medium"
    if fast_sl or high_mae or (vol_spike_bad and weak_sig):
        risk_level = "high"
    elif good_exit and trend >= cont_thr and struct == "continuation":
        risk_level = "low"

    eff = float(base)
    decision = "delay"
    reason_code = "REENTRY_DELAY_DEFAULT"
    market_ctx = "neutral"

    # B. Danger: extend cooldown / block
    if fast_sl:
        eff = min(max_cd, base * danger_mult * sl_m)
        decision = "block"
        reason_code = "REENTRY_BLOCKED_FAST_SL"
        market_ctx = "fast_stop"
    elif high_mae and exit_reason == "sl":
        eff = min(max_cd, base * 2.0 * sl_m)
        decision = "block"
        reason_code = "REENTRY_BLOCKED_HIGH_MAE"
        market_ctx = "adverse_excursion"
    elif vol_spike_bad and weak_sig:
        eff = min(max_cd, base * 1.8)
        decision = "delay"
        reason_code = "REENTRY_DELAY_VOL_WEAK_SIGNAL"
        market_ctx = "volatile_chop"
    elif strat == "breakout_momentum" and exit_reason == "sl" and hold_s is not None and float(hold_s) < fast_sl_max * 2:
        eff = min(max_cd, base * 2.2)
        decision = "block"
        reason_code = "REENTRY_BLOCKED_BREAKOUT_FAIL"
        market_ctx = "failed_breakout"
    elif strat == "liquidity_sweep_reversal" and exit_reason == "sl":
        eff = min(max_cd, base * 1.9 * sl_m)
        decision = "delay"
        reason_code = "REENTRY_DELAY_SWEEP_FAIL"
        market_ctx = "sweep_failed"

    # A. Continuation: shorten cooldown (only if not already danger)
    if decision == "delay" and reason_code == "REENTRY_DELAY_DEFAULT":
        if good_exit and trend >= cont_thr and struct == "continuation" and not vol_spike_bad:
            eff = max(min_cd, min(cont_cd * cont_m, base * 0.5))
            decision = "allow"
            reason_code = "REENTRY_ALLOWED_CONTINUATION"
            market_ctx = "trend_continuation"
        elif good_exit and trend >= cont_thr * 0.9 and not vol_spike_bad:
            eff = max(min_cd, min(base * 0.65, cont_cd * 1.35 * cont_m))
            decision = "allow"
            reason_code = "REENTRY_ALLOWED_PROFIT_CONTEXT"
            market_ctx = "post_profit"

    # C. Unclear market → strict
    if decision == "delay" and reason_code == "REENTRY_DELAY_DEFAULT":
        if 0.4 <= trend <= 0.62 and struct == "pullback":
            eff = max(min_cd, base * 0.85)
            decision = "allow_strict"
            reason_code = "REENTRY_ALLOW_STRICT_UNCLEAR"
            market_ctx = "uncertain_structure"

    # D. Mean reversion: shorten base cooldown when signal is strong and last exit was not a fast stop
    mr_cfg = cfg.get("mean_reversion_adaptive") or {}
    mr_on = bool(mr_cfg.get("enabled", False)) and strat == "mean_reversion"
    if (
        mr_on
        and decision == "delay"
        and (not bool(mr_cfg.get("not_after_fast_sl", True)) or not fast_sl)
        and sig_sc >= float(mr_cfg.get("min_signal_score", 0.58) or 0.58)
    ):
        tgt = mr_cfg.get("target_cooldown_seconds")
        if tgt is not None:
            try:
                eff = max(min_cd, min(max_cd, float(tgt)))
            except (TypeError, ValueError):
                eff = max(min_cd, min(max_cd, base * 0.5))
        else:
            frac = float(mr_cfg.get("cooldown_fraction_of_base", 0.5) or 0.5)
            eff = max(min_cd, min(max_cd, base * frac))
        decision = "allow"
        reason_code = "REENTRY_MR_ADAPTIVE_SHORT_COOLDOWN"
        market_ctx = "mr_high_score_relaxed_cooldown"

    # Optional loss-streak cooldown scaling, capped to avoid runaway cooldown.
    loss_mult = float(cfg.get("loss_streak_multiplier", 1.0) or 1.0)
    if loss_mult > 1.0:
        loss_mult = min(loss_mult, 1.5)
        if loss_streak >= int(cfg.get("loss_streak_reset_threshold", 3) or 3):
            eff = float(base)
        elif loss_streak > 0:
            eff = float(eff) * loss_mult
    adaptive_mult = float(eff) / max(float(base), 1e-9)
    eff = max(min_cd, min(max_cd, float(eff)))
    eff = min(float(eff), float(hard_cap_cd))
    details = {
        "previous_exit_reason": exit_reason,
        "market_context": market_ctx,
        "risk_level": risk_level,
        "structure_state": struct,
        "trend_strength": trend,
        "cooldown_components": {
            "base": int(round(base)),
            "adaptive_mult": round(adaptive_mult, 4),
            "loss_mult": round(loss_mult, 4),
            "hard_cap_seconds": int(round(hard_cap_cd)),
            "final": int(round(eff)),
        },
    }
    return {
        "decision": decision,
        "cooldown_effective_seconds": int(round(eff)),
        "reason_code": reason_code,
        "details": details,
    }
