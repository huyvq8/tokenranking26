"""
Validate conservative apply + baseline snapshot trước khi engine apply (Phase 3).
Spec: docs/v9/gate_tuning_phase_3_prep.md § E–G
"""
from __future__ import annotations

from typing import Any


def validate_conservative_apply_actions(
    actions: list[str] | None,
    cfg: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """
    Một apply chỉ một action nhỏ; cấm combo (vd. đổi mode + threshold cùng lúc).
    """
    c = cfg or {}
    cons = c.get("conservative_apply") or {}
    if cons.get("one_action_per_apply", True):
        if not actions or len(actions) != 1:
            return False, "one_action_per_apply: require exactly one action type"
    forbidden = cons.get("forbidden_action_combos") or []
    aset = {str(a).strip() for a in (actions or []) if str(a).strip()}
    for pair in forbidden:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        a, b = str(pair[0]), str(pair[1])
        if a in aset and b in aset:
            return False, f"forbidden_action_combo: {a} + {b}"
    allowed = cons.get("allowed_single_actions")
    if isinstance(allowed, list) and allowed and actions:
        act = str(actions[0]).strip()
        if act and act not in {str(x) for x in allowed}:
            return False, f"action not in allowed_single_actions: {act}"
    return True, ""


def validate_baseline_at_apply(baseline: dict[str, Any] | None, cfg: dict[str, Any] | None = None) -> tuple[bool, str]:
    """
    Baseline chụp ngay trước apply; đủ metric + window — không 'gần gần' không ghi ràng buộc.
    """
    if not isinstance(baseline, dict):
        return False, "baseline_at_apply must be an object"
    c = cfg or {}
    bl = c.get("baseline") or {}
    if str(bl.get("snapshot_timing") or "") not in ("", "immediately_before_apply"):
        pass
    wh = baseline.get("baseline_window_hours")
    if wh is None:
        return False, "baseline_window_hours is required"
    try:
        float(wh)
    except (TypeError, ValueError):
        return False, "baseline_window_hours must be numeric"
    if not baseline.get("captured_at"):
        return False, "captured_at (UTC ISO) is required"
    req = bl.get("required_metrics") or [
        "raw_candidates_avg",
        "signals_fired_avg",
        "opened_avg",
        "soft_blocked_avg",
        "hard_blocked_avg",
        "fast_stopout_rate",
        "avg_realized_r",
        "avg_pnl_per_trade",
        "close_trade_count",
    ]
    metrics = baseline.get("metrics")
    if not isinstance(metrics, dict):
        return False, "baseline.metrics object is required"
    for m in req:
        if m not in metrics:
            return False, f"baseline.metrics missing: {m}"
        if metrics.get(m) is None:
            return False, f"baseline.metrics[{m}] is null"
    if bl.get("fail_on_non_empty_missing_metrics"):
        miss = baseline.get("missing_metrics")
        if isinstance(miss, list) and len(miss) > 0:
            return False, f"baseline.missing_metrics non-empty: {miss}"
    return True, ""


def can_confirm_good(
    *,
    close_count: int,
    elapsed_minutes: float,
    cfg: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """Không confirm good quá sớm (đủ closes + đủ thời gian)."""
    c = cfg or {}
    conf = c.get("confirmation") or {}
    min_any = int(conf.get("min_close_trades_before_any_confirmation") or 5)
    min_good = int(conf.get("min_close_trades_for_confirmed_good") or 12)
    min_min = float(conf.get("min_elapsed_minutes_for_confirmed_good") or 180)
    if close_count < min_any:
        return False, f"close_count {close_count} < min_close_trades_before_any_confirmation {min_any}"
    if close_count < min_good:
        return False, f"close_count {close_count} < min_close_trades_for_confirmed_good {min_good}"
    if elapsed_minutes < min_min:
        return False, f"elapsed {elapsed_minutes}m < min_elapsed_minutes_for_confirmed_good {min_min}"
    return True, ""
