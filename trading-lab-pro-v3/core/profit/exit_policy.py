"""
Strategy + regime aware exit policy (TP/SL at entry, break-even, lock-profit move SL).

Config: config/exit_policy.v1.json
"""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.strategies.base import StrategySignal
_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_PATH = _ROOT / "config" / "exit_policy.v1.json"
EXIT_POLICY_VERSION = "v1"


def load_exit_policy_config(path: Path | None = None) -> dict[str, Any]:
    p = path or _DEFAULT_PATH
    if not p.exists():
        return {"enabled": False, "version": EXIT_POLICY_VERSION, "by_strategy": {}}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"enabled": False, "version": EXIT_POLICY_VERSION, "by_strategy": {}}


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in overlay.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def normalize_strategy_key(name: str | None) -> str:
    s = (name or "").strip()
    if not s:
        return "trend_following"
    if s.startswith("short_"):
        return "breakout_momentum"
    return s


def resolve_exit_policy_for_trade(
    strategy_name: str | None,
    regime: str | None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Merge by_strategy[strategy] with regime_overrides[regime][strategy].
    Regime: high_momentum | balanced | risk_off (from derive_regime).
    """
    c = cfg or load_exit_policy_config()
    sk = normalize_strategy_key(strategy_name)
    bys = c.get("by_strategy") or {}
    base = deepcopy(bys.get(sk) or bys.get("trend_following") or {})
    reg = (regime or "balanced").strip().lower()
    ro = (c.get("regime_overrides") or {}).get(reg) or {}
    ov = (ro.get(sk) or {}) if isinstance(ro, dict) else {}
    return _deep_merge(base, ov)


def _clamp_sl_pct(sl_pct: float, policy: dict[str, Any]) -> float:
    lo = float(policy.get("min_sl_pct", 0.5) or 0.5)
    hi = float(policy.get("max_sl_pct", 5.0) or 5.0)
    return max(lo, min(hi, sl_pct))


def compute_tp_sl_distances(
    *,
    entry: float,
    side: str,
    atr: float | None,
    policy: dict[str, Any],
) -> tuple[float, float, dict[str, Any]]:
    """
    Returns (sl_distance, tp_distance, debug) in price units for long/short symmetric distances.
    tp_mode atr_or_pct_cap: tp_dist = min(tp_atr_mult * atr, tp_pct_cap% of entry); sl from sl_atr_mult * atr clamped.
    """
    mode = (policy.get("tp_mode") or "atr_or_pct_cap").strip()
    meta: dict[str, Any] = {"tp_mode": mode, "atr": atr}
    if entry <= 0:
        return 0.0, 0.0, meta
    tp_cap_pct = float(policy.get("tp_pct_cap", 3.0) or 3.0) / 100.0
    tp_cap_dist = abs(entry) * tp_cap_pct
    tp_atr_m = float(policy.get("tp_atr_mult", 1.2) or 1.2)
    sl_atr_m = float(policy.get("sl_atr_mult", 1.1) or 1.1)
    if atr is None or atr <= 0 or mode != "atr_or_pct_cap":
        # fallback: pct-only
        sl_pct = _clamp_sl_pct(float(policy.get("max_sl_pct", 2.0) or 2.0), policy) / 100.0
        tp_dist = min(tp_cap_dist, entry * float(policy.get("tp_pct_cap", 3.0) or 3.0) / 100.0)
        sl_dist = entry * sl_pct
        meta["fallback"] = "pct_only_no_atr"
        return sl_dist, tp_dist, meta

    tp_from_atr = tp_atr_m * float(atr)
    tp_dist = min(tp_from_atr, tp_cap_dist)
    sl_pct_raw = (sl_atr_m * float(atr)) / max(entry, 1e-12) * 100.0
    sl_pct_clamped = _clamp_sl_pct(sl_pct_raw, policy)
    sl_dist = entry * (sl_pct_clamped / 100.0)
    meta.update(
        {
            "tp_from_atr": round(tp_from_atr, 8),
            "tp_cap_dist": round(tp_cap_dist, 8),
            "tp_dist_effective": round(tp_dist, 8),
            "sl_pct_clamped": round(sl_pct_clamped, 4),
        }
    )
    return sl_dist, tp_dist, meta


def apply_exit_policy_to_signal_at_entry(
    signal: StrategySignal,
    *,
    regime: str,
    atr: float | None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """
    Mutates signal.stop_loss / take_profit when policy enabled and atr_or_pct_cap.
    Sets signal._exit_policy_snapshot for execution KPI.
    Returns snapshot dict or None if skipped.
    """
    c = cfg or load_exit_policy_config()
    if not c.get("enabled", False):
        return None
    pol = resolve_exit_policy_for_trade(signal.strategy_name, regime, c)
    entry = float(signal.entry_price or 0)
    if entry <= 0:
        return None
    side = (signal.side or "long").strip().lower()
    sl_dist, tp_dist, dist_meta = compute_tp_sl_distances(
        entry=entry, side=side, atr=atr, policy=pol
    )
    if sl_dist <= 0 or tp_dist <= 0:
        return None
    if side == "long":
        new_sl = entry - sl_dist
        new_tp = entry + tp_dist
    else:
        new_sl = entry + sl_dist
        new_tp = entry - tp_dist
    signal.stop_loss = new_sl
    signal.take_profit = new_tp
    tp_pct = abs(new_tp - entry) / entry * 100.0
    sl_pct = abs(entry - new_sl) / entry * 100.0
    snap = {
        "exit_policy_version": c.get("version") or EXIT_POLICY_VERSION,
        "exit_strategy_policy": normalize_strategy_key(signal.strategy_name),
        "exit_regime_policy": (regime or "balanced").strip().lower(),
        "tp_pct_at_entry": round(tp_pct, 4),
        "sl_pct_at_entry": round(sl_pct, 4),
        "be_enabled": bool(pol.get("be_enabled", True)),
        "be_trigger_r": float(pol.get("be_trigger_r", 1.0) or 1.0),
        "lock_profit_trigger_r": float(pol.get("lock_profit_trigger_r", 1.2) or 1.2),
        "lock_profit_keep_r": float(pol.get("lock_profit_keep_r", 0.35) or 0.35),
        "min_hold_seconds_before_be": int(pol.get("min_hold_seconds_before_be", 0) or 0),
        "min_hold_seconds_before_lock": int(pol.get("min_hold_seconds_before_lock", 0) or 0),
        "distance_meta": dist_meta,
    }
    setattr(signal, "_exit_policy_snapshot", snap)
    return snap


@dataclass
class ExitPolicyMoveResult:
    suggested_sl: float
    move_sl_reason: str
    reason_human: str
    trigger_r: float
    hold_seconds: float
    policy_snapshot: dict[str, Any]


def _risk_per_unit(entry: float, initial_sl: float | None, side: str) -> float | None:
    if initial_sl is None or entry <= 0:
        return None
    if side == "long":
        d = entry - float(initial_sl)
    else:
        d = float(initial_sl) - entry
    if d <= 0:
        return None
    return float(d)


def _unrealized_r(entry: float, price: float, side: str, risk_per_unit: float) -> float:
    if risk_per_unit <= 0:
        return 0.0
    if side == "long":
        return (price - entry) / risk_per_unit
    return (entry - price) / risk_per_unit


def evaluate_exit_policy_move_sl(
    position: Any,
    current_price: float,
    hold_seconds: float,
    regime: str,
    cfg: dict[str, Any] | None = None,
) -> ExitPolicyMoveResult | None:
    """
    Break-even and lock-profit move SL only when R and hold-time gates pass.
    Lock-profit takes precedence when both qualify (higher threshold).
    """
    c = cfg or load_exit_policy_config()
    if not c.get("enabled", False):
        return None
    pol = resolve_exit_policy_for_trade(getattr(position, "strategy_name", None), regime, c)
    entry = float(getattr(position, "entry_price", 0) or 0)
    side = (getattr(position, "side", "long") or "long").strip().lower()
    if entry <= 0:
        return None
    ini_sl = getattr(position, "initial_stop_loss", None)
    if ini_sl is None:
        ini_sl = getattr(position, "stop_loss", None)
    rpu = _risk_per_unit(entry, float(ini_sl) if ini_sl is not None else None, side)
    if rpu is None or rpu <= 0:
        return None
    ur = _unrealized_r(entry, float(current_price), side, rpu)
    cur_sl = float(getattr(position, "stop_loss", 0) or 0)

    # Lock profit first (stricter)
    if bool(pol.get("lock_profit_enabled", True)):
        ltrig = float(pol.get("lock_profit_trigger_r", 1.0) or 1.0)
        lhold = float(pol.get("min_hold_seconds_before_lock", 0) or 0)
        lkeep = float(pol.get("lock_profit_keep_r", 0.35) or 0.35)
        if ur >= ltrig and hold_seconds >= lhold:
            if side == "long":
                new_sl = entry + lkeep * rpu
                if new_sl > cur_sl and new_sl < current_price:
                    return ExitPolicyMoveResult(
                        suggested_sl=round(new_sl, 8),
                        move_sl_reason="lock_profit",
                        reason_human="exit_policy lock_profit",
                        trigger_r=ur,
                        hold_seconds=hold_seconds,
                        policy_snapshot=pol,
                    )
            else:
                new_sl = entry - lkeep * rpu
                if new_sl < cur_sl and new_sl > current_price:
                    return ExitPolicyMoveResult(
                        suggested_sl=round(new_sl, 8),
                        move_sl_reason="lock_profit",
                        reason_human="exit_policy lock_profit",
                        trigger_r=ur,
                        hold_seconds=hold_seconds,
                        policy_snapshot=pol,
                    )

    if bool(pol.get("be_enabled", True)):
        btrig = float(pol.get("be_trigger_r", 0.8) or 0.8)
        boff = float(pol.get("be_offset_r", 0.0) or 0.0)
        bhold = float(pol.get("min_hold_seconds_before_be", 0) or 0)
        if ur >= btrig and hold_seconds >= bhold:
            if side == "long":
                new_sl = entry + boff * rpu
                if new_sl > cur_sl and new_sl < current_price:
                    return ExitPolicyMoveResult(
                        suggested_sl=round(new_sl, 8),
                        move_sl_reason="break_even",
                        reason_human="exit_policy break_even",
                        trigger_r=ur,
                        hold_seconds=hold_seconds,
                        policy_snapshot=pol,
                    )
            else:
                new_sl = entry - boff * rpu
                if new_sl < cur_sl and new_sl > current_price:
                    return ExitPolicyMoveResult(
                        suggested_sl=round(new_sl, 8),
                        move_sl_reason="break_even",
                        reason_human="exit_policy break_even",
                        trigger_r=ur,
                        hold_seconds=hold_seconds,
                        policy_snapshot=pol,
                    )
    return None


def exit_reason_detail_from_note(note: str | None, close_source: str | None) -> str:
    n = (note or "").lower()
    cs = (close_source or "").strip().lower()
    if "tp kích hoạt" in n or "take profit" in n or "tp_hit" in n or cs == "tp_hit":
        return "tp"
    if "sl kích hoạt" in n or "stop loss" in n or cs == "sl_hit":
        if "break_even" in n or "breakeven" in n or "be " in n:
            return "break_even"
        if "lock" in n and "profit" in n:
            return "lock_profit"
        return "sl"
    if "đóng chủ động" in n or "proactive" in n or "time-stop" in n or "max_hold" in n:
        if "risk_off" in n:
            return "risk_off"
        if "h" in n and ("giữ" in n or "hold" in n):
            return "timeout"
        return "timeout"
    if "proactive exit" in n:
        return "risk_off" if "reversal" in n else "timeout"
    if "thesis" in n:
        return "manual"
    if cs == "manual_close":
        return "manual"
    return "unknown"


__all__ = [
    "EXIT_POLICY_VERSION",
    "ExitPolicyMoveResult",
    "apply_exit_policy_to_signal_at_entry",
    "compute_tp_sl_distances",
    "evaluate_exit_policy_move_sl",
    "exit_reason_detail_from_note",
    "load_exit_policy_config",
    "normalize_strategy_key",
    "resolve_exit_policy_for_trade",
]
