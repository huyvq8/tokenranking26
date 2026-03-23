"""
Canonical reason_codes emitted by entry pipelines — single source for config / coverage reports.
Cập nhật khi thêm gate mới trong entry_context_gates hoặc entry_timing.
"""
from __future__ import annotations

# core/signals/entry_context_gates.py (phase1–3 failures)
CONTEXT_GATE_REASON_CODES: frozenset[str] = frozenset(
    {
        "CONTEXT_GATE_NATIVE_FIELDS_MISSING",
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
        "CONTEXT_GATE_STRUCTURE_BREAK",
    }
)

# core/signals/entry_timing.py (long path; short skips most)
ENTRY_TIMING_REASON_CODES: frozenset[str] = frozenset(
    {
        "ADAPTIVE_REENTRY_STRICT_FAIL",
        "ENTRY_COOLDOWN",
        "ENTRY_NO_KLINES",
        "ENTRY_WEAK_BODY",
        "ENTRY_LOW_VOLUME_SPIKE",
        "ENTRY_FAR_FROM_VWAP",
        "ENTRY_EXTENDED_CANDLE",
        "ENTRY_CHASE_TOP",
        "ENTRY_NO_RETEST",
        "ENTRY_LATE_EXTENSION",
    }
)

PLANNED_R_GATE_CODES: frozenset[str] = frozenset({"CANDIDATE_LOW_PLANNED_R"})

ALL_REGISTRY_GATE_CODES: frozenset[str] = (
    CONTEXT_GATE_REASON_CODES | ENTRY_TIMING_REASON_CODES | PLANNED_R_GATE_CODES
)


def registry_codes_by_prefix(prefix: str) -> frozenset[str]:
    p = (prefix or "").strip().upper()
    return frozenset(x for x in ALL_REGISTRY_GATE_CODES if x.startswith(p))
