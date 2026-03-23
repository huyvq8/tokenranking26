"""
Read-only activation diagnostics for execution_policy — log_decision only, no trade behavior change.

Event: execution_policy_activation
Payload: phase in (
    tier_resolver_eval | tier_resolved | soft_pass_eval | cooldown_bypass_eval | cooldown_hit |
    entry_timing_outcome | soft_pass_path
)
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from core.execution import execution_policy as _ep_loader

_POLICY_PATH: Path = _ep_loader._CONFIG_PATH


def _eff_score_bucket_for_hit(es: Any) -> str | None:
    if es is None:
        return None
    try:
        v = float(es)
    except (TypeError, ValueError):
        return None
    if v < 0.6:
        return "lt_0.6"
    if v < 0.7:
        return "0.6_0.7"
    if v < 0.8:
        return "0.7_0.8"
    if v < 0.9:
        return "0.8_0.9"
    return "gte_0.9"


def diagnostics_log_enabled() -> bool:
    try:
        from core.execution.execution_policy import load_execution_policy

        d = (load_execution_policy().get("diagnostics") or {})
        return bool(d.get("log_activation_events", True))
    except Exception:
        return True


def execution_policy_config_snapshot() -> dict[str, Any]:
    """Subset of resolved policy + file mtime for reports (no secrets)."""
    try:
        from core.execution.execution_policy import load_execution_policy

        pol = load_execution_policy()
    except Exception:
        pol = {}
    _root = Path(__file__).resolve().parent.parent.parent
    try:
        _rel = str(_POLICY_PATH.relative_to(_root))
    except ValueError:
        _rel = str(_POLICY_PATH)
    _cb = (pol.get("cooldown") or {}).get("strong_bypass") or {}
    _sw = (pol.get("entry_confirmation") or {}).get("soft_pass_weak_body") or {}
    _sv = (pol.get("entry_confirmation") or {}).get("soft_pass_low_volume_spike") or {}
    snap: dict[str, Any] = {
        "config_path": _rel,
        "execution_policy.enabled": bool(pol.get("enabled")),
        "enabled": bool(pol.get("enabled")),
        "diagnostics": pol.get("diagnostics") or {},
        "tier_thresholds": pol.get("tier_thresholds") or {},
        "soft_pass.allow_tiers": {
            "weak_body": list(_sw.get("allow_tiers") or []),
            "volume_spike": list(_sv.get("allow_tiers") or []),
        },
        "soft_pass_allow_tiers": {
            "weak_body": list(_sw.get("allow_tiers") or []),
            "volume_spike": list(_sv.get("allow_tiers") or []),
        },
        "soft_pass.min_effective_signal_score": {
            "weak_body": float(_sw.get("min_effective_signal_score", 0.72) or 0.72),
            "volume_spike": float(_sv.get("min_effective_signal_score", 0.74) or 0.74),
        },
        "soft_pass_min_effective_score": {
            "weak_body": float(_sw.get("min_effective_signal_score", 0.72) or 0.72),
            "volume_spike": float(_sv.get("min_effective_signal_score", 0.74) or 0.74),
        },
        "cooldown_bypass.allow_tiers": list(_cb.get("allow_tiers") or []),
        "cooldown_bypass.min_effective_signal_score": float(_cb.get("min_effective_signal_score", 0.78) or 0.78),
        "cooldown_bypass.min_planned_r_multiple": float(_cb.get("min_planned_r_multiple", 0.82) or 0.82),
        "cooldown_bypass.rate_limit": {
            "max_bypasses_per_symbol_per_window": int(_cb.get("max_bypasses_per_symbol_per_window", 2) or 2),
            "window_seconds": int(_cb.get("window_seconds", 3600) or 3600),
        },
        "cooldown_bypass": {
            "allow_tiers": list(_cb.get("allow_tiers") or []),
            "min_effective_signal_score": float(_cb.get("min_effective_signal_score", 0.78) or 0.78),
            "min_planned_r_multiple": float(_cb.get("min_planned_r_multiple", 0.82) or 0.82),
            "max_bypasses_per_symbol_per_window": int(_cb.get("max_bypasses_per_symbol_per_window", 2) or 2),
        },
        "tradability_rescue.enabled": bool((pol.get("tradability_rescue") or {}).get("enabled", False)),
        "tradability_rescue_enabled": bool((pol.get("tradability_rescue") or {}).get("enabled", False)),
    }
    try:
        st = _POLICY_PATH.stat()
        snap["config_mtime_unix"] = int(st.st_mtime)
        snap["config_size_bytes"] = int(st.st_size)
    except Exception:
        snap["config_mtime_unix"] = None
        snap["config_size_bytes"] = None
    return snap


def _emit(phase: str, payload: dict[str, Any], *, symbol: str | None, strategy_name: str | None) -> None:
    if not diagnostics_log_enabled():
        return
    try:
        from core.observability.decision_log import log_decision

        pl = {"phase": phase, **payload}
        log_decision(
            "execution_policy_activation",
            pl,
            symbol=symbol,
            strategy_name=strategy_name,
            reason_code=f"EPA_{phase.upper()}",
        )
    except Exception:
        pass


def emit_tier_resolver_eval(
    *,
    symbol: str,
    strategy_name: str,
    trace: dict[str, Any],
    signal_source: str | None = None,
) -> None:
    """Log tier resolution inputs + funnel counters (read-only)."""
    pl = dict(trace)
    pl["signal_source"] = (str(signal_source).strip() if signal_source else None)
    _emit("tier_resolver_eval", pl, symbol=symbol, strategy_name=strategy_name)


def emit_tier_resolved(
    *,
    symbol: str,
    strategy_name: str,
    tier: str,
    policy_enabled: bool,
    confidence: float | None,
    effective_signal_score: float | None,
    planned_r_multiple: float | None,
    side: str | None = None,
    signal_source: str | None = None,
) -> None:
    _emit(
        "tier_resolved",
        {
            "execution_policy_enabled": bool(policy_enabled),
            "tier": tier,
            "confidence": round(float(confidence), 4) if confidence is not None else None,
            "effective_signal_score": round(float(effective_signal_score), 4)
            if effective_signal_score is not None
            else None,
            "planned_r_multiple": planned_r_multiple,
            "planned_r_multiple_is_none": planned_r_multiple is None,
            "side": (side or "").strip().lower() or None,
            "signal_source": (str(signal_source).strip() if signal_source else None),
            "config_snapshot_time_unix": int(time.time()),
        },
        symbol=symbol,
        strategy_name=strategy_name,
    )


def emit_soft_pass_eval(
    *,
    symbol: str,
    strategy_name: str,
    gate: str,
    tier: str,
    applied: bool,
    denial_reason: str | None,
    effective_signal_score: float | None,
    side: str | None = None,
    signal_source: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    pl: dict[str, Any] = {
        "gate": gate,
        "tier": tier,
        "applied": bool(applied),
        "denial_reason": denial_reason or ("none" if applied else "unknown"),
        "effective_signal_score": round(float(effective_signal_score), 4)
        if effective_signal_score is not None
        else None,
        "side": (side or "").strip().lower() or None,
        "signal_source": (str(signal_source).strip() if signal_source else None),
    }
    if extra:
        pl["extra"] = extra
    _emit("soft_pass_eval", pl, symbol=symbol, strategy_name=strategy_name)


def emit_cooldown_hit(
    *,
    symbol: str,
    strategy_name: str,
    side: str,
    context: str,
    tier: str,
    planned_r_multiple: float | None,
    effective_signal_score: float | None,
    signal_source: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    pl: dict[str, Any] = {
        "cooldown_context": context,
        "tier": tier,
        "side": (side or "").strip().lower() or None,
        "planned_r_multiple": planned_r_multiple,
        "planned_r_multiple_is_none": planned_r_multiple is None,
        "effective_signal_score": round(float(effective_signal_score), 4)
        if effective_signal_score is not None
        else None,
        "signal_source": (str(signal_source).strip() if signal_source else None),
        "effective_signal_score_bucket": _eff_score_bucket_for_hit(effective_signal_score),
    }
    if extra:
        pl["extra"] = extra
    _emit("cooldown_hit", pl, symbol=symbol, strategy_name=strategy_name)


def emit_cooldown_bypass_eval(
    *,
    symbol: str,
    strategy_name: str,
    context: str,
    tier: str,
    applied: bool,
    denial_reason: str | None,
    planned_r_multiple: float | None,
    effective_signal_score: float | None,
    side: str | None = None,
    signal_source: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    pl: dict[str, Any] = {
        "cooldown_context": context,
        "tier": tier,
        "applied": bool(applied),
        "denial_reason": denial_reason or ("none" if applied else "unknown"),
        "planned_r_multiple": planned_r_multiple,
        "planned_r_multiple_is_none": planned_r_multiple is None,
        "effective_signal_score": round(float(effective_signal_score), 4)
        if effective_signal_score is not None
        else None,
        "side": (side or "").strip().lower() or None,
        "signal_source": (str(signal_source).strip() if signal_source else None),
    }
    if extra:
        pl["extra"] = extra
    _emit("cooldown_bypass_eval", pl, symbol=symbol, strategy_name=strategy_name)


def emit_entry_timing_outcome(
    *,
    symbol: str,
    strategy_name: str,
    side: str,
    ok: bool,
    reason_code: str,
    tier: str,
    pass_tier: str,
    cooldown_bypass: bool,
) -> None:
    _emit(
        "entry_timing_outcome",
        {
            "ok": bool(ok),
            "reason_code": str(reason_code or ""),
            "execution_priority_tier": tier,
            "pass_tier": str(pass_tier or ""),
            "cooldown_policy_bypass": bool(cooldown_bypass),
            "side": (side or "").strip().lower() or None,
        },
        symbol=symbol,
        strategy_name=strategy_name,
    )


def emit_soft_pass_path_skip(
    *,
    symbol: str,
    strategy_name: str,
    tier: str,
    side: str,
    skip_reason: str,
    extra: dict[str, Any] | None = None,
) -> None:
    pl: dict[str, Any] = {
        "outcome": "skipped",
        "skip_reason": str(skip_reason or ""),
        "tier": tier,
        "side": (side or "").strip().lower() or None,
    }
    if extra:
        pl["extra"] = extra
    _emit("soft_pass_path", pl, symbol=symbol, strategy_name=strategy_name)


__all__ = [
    "diagnostics_log_enabled",
    "emit_cooldown_bypass_eval",
    "emit_cooldown_hit",
    "emit_entry_timing_outcome",
    "emit_soft_pass_eval",
    "emit_soft_pass_path_skip",
    "emit_tier_resolver_eval",
    "emit_tier_resolved",
    "execution_policy_config_snapshot",
]
