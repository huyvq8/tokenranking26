"""
Gate được phép đưa vào auto-tuning (soft / penalty) — không gồm hard-risk.
Spec: docs/v9/auto_gate_tuning_and_essential_dashboard.md §1–2.
"""
from __future__ import annotations

from typing import Any

# Không bao giờ auto-tune (doc §1)
NEVER_AUTO_TUNE_PREFIXES: tuple[str, ...] = (
    "KILL_SWITCH",
    "VOLATILITY_GUARD",
    "PRE_SIZING_",
    "DATA_ERROR",
    "MARGIN_",
    "LEVERAGE_",
    "EXPLORATION_QUOTA",
    "EXPLORATION_NOTION",
    "PENALTY_TIER_REJECT",
)

NEVER_AUTO_TUNE_CODES: frozenset[str] = frozenset(
    {
        "ENTRY_COOLDOWN",
        "ADAPTIVE_REENTRY_STRICT_FAIL",
        "ENTRY_NO_KLINES",
        "CONTEXT_GATE_NATIVE_FIELDS_MISSING",
        "CONTEXT_GATE_STRUCTURE_BREAK",
    }
)

# Mặc định cho Phase 1 — chỉ các gate đã map penalty trong anti_freeze
DEFAULT_TUNABLE_GATE_CODES: frozenset[str] = frozenset(
    {
        "ENTRY_WEAK_BODY",
        "ENTRY_LOW_VOLUME_SPIKE",
        "ENTRY_FAR_FROM_VWAP",
        "ENTRY_LATE_EXTENSION",
        "ENTRY_EXTENDED_CANDLE",
        "ENTRY_CHASE_TOP",
        "ENTRY_NO_RETEST",
        "CANDIDATE_LOW_PLANNED_R",
        "CONTEXT_GATE_EXTENSION_SCORE",
        "CONTEXT_GATE_SETUP_QUALITY",
        "CONTEXT_GATE_ENTRY_STYLE",
        "CONTEXT_GATE_DISTANCE_FROM_HIGH",
        "CONTEXT_GATE_RECENT_REJECTION_HIGH",
        "CONTEXT_GATE_BARS_SINCE_HIGH",
        "CONTEXT_GATE_FAILED_BREAKOUT",
        "CONTEXT_GATE_PULLBACK_SPEED",
        "CONTEXT_GATE_PULLBACK_VOLUME",
        "CONTEXT_GATE_RECLAIM_QUALITY",
    }
)


def is_never_auto_tune(code: str) -> bool:
    c = (code or "").strip().upper()
    if c in NEVER_AUTO_TUNE_CODES:
        return True
    return any(c.startswith(p) for p in NEVER_AUTO_TUNE_PREFIXES)


def tunable_gate_codes(cfg: dict[str, Any] | None = None) -> frozenset[str]:
    if cfg and isinstance(cfg.get("tunable_gates"), list):
        return frozenset(str(x).strip() for x in cfg["tunable_gates"] if str(x).strip())
    return DEFAULT_TUNABLE_GATE_CODES


def gate_tuning_meta(code: str) -> dict[str, Any]:
    """Gợi ý action — threshold thực tế nằm entry_timing.v1 / context gates JSON."""
    c = (code or "").strip()
    kind = "penalty_mode"
    if c.startswith("CONTEXT_GATE_"):
        kind = "context_gate"
    elif c.startswith("ENTRY_"):
        kind = "entry_timing"
    elif c == "CANDIDATE_LOW_PLANNED_R":
        kind = "planned_r"
    return {
        "gate_code": c,
        "kind": kind,
        "allowed_actions": ["recommend_penalty_delta", "recommend_threshold", "recommend_hard_to_soft"],
        "cooldown_hours_default": 6,
        "max_penalty_step": 0.02,
        "max_threshold_relax_pct": 5,
    }
