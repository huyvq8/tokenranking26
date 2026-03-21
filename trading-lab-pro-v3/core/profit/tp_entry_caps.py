"""Clamp mean-reversion entry TP toward achievable distance (ATR + optional learned % from history)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.reflection.sl_tp_update import get_learned_max_tp_pct
from core.strategies.signal_structure import atr_mean_range


def clamp_mean_reversion_entry_take_profits(
    signal: Any,
    *,
    klines_1h: list | None,
    db: Session | None,
    portfolio_id: int | None,
    profit_cfg: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if (getattr(signal, "strategy_name", "") or "") != "mean_reversion":
        return None
    if (getattr(signal, "side", "") or "").lower() != "long":
        return None
    root = profit_cfg or {}
    caps_cfg = (root.get("take_profit_entry_caps") or {}).get("mean_reversion") or {}
    if caps_cfg.get("enabled") is False:
        return None
    entry = float(getattr(signal, "entry_price", 0) or 0)
    if entry <= 0:
        return None
    period = int(caps_cfg.get("atr_period", 14) or 14)
    atr = atr_mean_range(klines_1h or [], period)
    max_tp_atr = float(caps_cfg.get("max_tp_atr_multiple", 1.25) or 1.25)
    max_ext_atr = float(caps_cfg.get("max_tp_extended_atr_multiple", 1.65) or 1.65)

    learned = None
    if db is not None and portfolio_id and caps_cfg.get("use_learned_pct_cap", True) is not False:
        pct = float(caps_cfg.get("learned_pct_percentile", 70) or 70)
        min_tr = int(caps_cfg.get("learned_pct_min_trades", 5) or 5)
        learned = get_learned_max_tp_pct(
            db,
            portfolio_id,
            symbol=getattr(signal, "symbol", None),
            side="long",
            percentile=pct,
            min_trades=min_tr,
        )

    caps_tp: list[float] = []
    caps_ext: list[float] = []
    if atr and atr > 0:
        caps_tp.append(entry + max_tp_atr * atr)
        caps_ext.append(entry + max_ext_atr * atr)
    if learned is not None and learned > 0:
        le = entry * (1.0 + learned)
        caps_tp.append(le)
        caps_ext.append(le)

    combined_tp = min(caps_tp) if caps_tp else None
    combined_ext = min(caps_ext) if caps_ext else None

    diag: dict[str, Any] = {
        "learned_max_tp_pct": learned,
        "cap_tp": combined_tp,
        "cap_extended": combined_ext,
    }
    changed = False
    tp = getattr(signal, "take_profit", None)
    if tp is not None and combined_tp is not None:
        cur = float(tp)
        if cur > entry and cur > combined_tp:
            signal.take_profit = round(combined_tp, 6)
            changed = True
            diag["take_profit_clamped_to"] = signal.take_profit
    tex = getattr(signal, "take_profit_extended", None)
    if tex is not None and combined_ext is not None:
        cur_e = float(tex)
        if cur_e > entry and cur_e > combined_ext:
            signal.take_profit_extended = round(combined_ext, 6)
            changed = True
            diag["take_profit_extended_clamped_to"] = signal.take_profit_extended

    if not changed:
        return None
    return diag
