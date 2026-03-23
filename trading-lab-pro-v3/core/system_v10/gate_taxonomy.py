"""
System v10 Phase 1 — map reason_code → gate group + blocking stage (observability only).
Nhóm: setup_validity | execution_safety | portfolio_intelligence
"""
from __future__ import annotations

from typing import Any

SETUP = "setup_validity"
EXEC = "execution_safety"
PORT = "portfolio_intelligence"

GATE_GROUPS = frozenset({SETUP, EXEC, PORT})


def v10_attribution_for_reason_code(reason_code: str | None) -> dict[str, str]:
    """
    Returns keys: v10_gate_group, v10_blocking_stage, v10_tradability_attribution
    (tradability: none | floor | policy_squeeze | exchange_min — advisory label).
    """
    rc = (reason_code or "").strip().upper()
    if not rc:
        return {
            "v10_gate_group": SETUP,
            "v10_blocking_stage": "UNKNOWN",
            "v10_tradability_attribution": "none",
        }

    def out(gg: str, stage: str, trad: str = "none") -> dict[str, str]:
        return {
            "v10_gate_group": gg,
            "v10_blocking_stage": stage,
            "v10_tradability_attribution": trad,
        }

    # --- Portfolio intelligence ---
    if rc.startswith("BRAIN_V4_") or rc.startswith("CORRELATION_"):
        return out(PORT, "POLICY_BRAIN_CORRELATION")
    if rc in (
        "COMBO_BLOCKED_EDGE",
        "COMBO_BLOCKED",
        "SCALE_IN_REJECTED",
        "MAX_CONCURRENT_TRADES_BUCKET",
        "MAX_CONCURRENT_TRADES",
        "MAX_OPEN_POSITIONS_REACHED",
        "MAX_POSITIONS_PER_SYMBOL_REACHED",
        "CONSECUTIVE_LOSS_STOP",
        "DAILY_KILL_SWITCH",
        "EXPLORATION_QUOTA_FULL",
        "NOTIONAL_CAPPED_BY_POLICY",
        "REDUCED_TOO_MUCH_BY_POLICY",
    ):
        if rc in ("CONSECUTIVE_LOSS_STOP", "DAILY_KILL_SWITCH"):
            return out(PORT, "RISK_STATE")
        if rc.startswith("MAX_") or "CONCURRENT" in rc:
            return out(PORT, "CAPACITY")
        if rc == "SCALE_IN_REJECTED":
            return out(PORT, "SCALE_IN")
        if rc == "NOTIONAL_CAPPED_BY_POLICY" or rc == "REDUCED_TOO_MUCH_BY_POLICY":
            return out(PORT, "POLICY_CAP", "policy_squeeze")
        if rc == "EXPLORATION_QUOTA_FULL":
            return out(PORT, "EXPLORATION_QUOTA")
        return out(PORT, "COMBO_OR_EDGE_POLICY")
    if rc.startswith("EXPLORATION_QUOTA"):
        return out(PORT, "EXPLORATION_QUOTA")

    # --- Execution safety (market / bot / sizing infra) ---
    if rc == "BOT_EDGE_MIN_SCORE" or rc.startswith("BOT_EDGE"):
        return out(EXEC, "BOT_EDGE")
    if rc.startswith("VOLATILITY_") or rc.startswith("VOLUME_"):
        if rc == "VOLATILITY_REDUCED_TOO_SMALL":
            return out(EXEC, "POST_SIZING", "floor")
        return out(EXEC, "MARKET_GUARD")
    if rc in (
        "BELOW_EXCHANGE_MIN_NOTIONAL",
        "BELOW_MIN_QTY",
        "ZERO_AFTER_STEP_ROUNDING",
        "SIZE_TOO_SMALL_POST_SIZING",
    ):
        return out(EXEC, "SIZING_EXCHANGE", "exchange_min")
    if rc in (
        "BELOW_INTERNAL_MIN_TRADE_USD",
        "PRE_SIZE_BELOW_MIN",
        "PRE_SIZING_BELOW_MIN_EXECUTABLE",
        "PRE_BRAIN_TRADABILITY_GUARD",
        "SIZING_CLASSIFY_UNEXPECTED_GE_MIN",
    ):
        return out(EXEC, "TRADABILITY_FLOOR", "floor")
    if rc == "PENALTY_TIER_REJECT":
        return out(EXEC, "PENALTY_OR_SOFT_GATE")

    # --- Setup validity ---
    if rc.startswith("CONTEXT_GATE_") or rc.startswith("ENTRY_CONTEXT_"):
        return out(SETUP, "CONTEXT_GATE")
    if rc.startswith("ENTRY_TIMING_") or rc.startswith("ENTRY_LOW_"):
        return out(SETUP, "ENTRY_TIMING_OR_FILTER")
    if rc in (
        "STRUCTURAL_LEVELS",
        "SIGNAL_LEVELS_ATR_CAP",
        "ENTRY_COOLDOWN",
        "MR_NO_REVERSAL_CONFIRMATION",
        "MR_REVERSAL_DOWNGRADED",
        "STOP_DISTANCE_TOO_TIGHT",
        "STOP_DISTANCE_FLOOR_APPLIED",
        "TP_ENTRY_CAP_APPLIED",
        "CANDIDATE_LOW_PLANNED_R",
    ):
        return out(SETUP, "SIGNAL_OR_STRUCTURE")
    if rc.startswith("MR_") or rc.startswith("CANDIDATE_"):
        return out(SETUP, "SIGNAL_OR_STRUCTURE")
    if rc.startswith("ADVISORY_"):
        return out(SETUP, "ADVISORY_NON_EXEC")

    return out(SETUP, "UNCLASSIFIED")


def merge_v10_attribution_into_payload(
    payload: dict[str, Any],
    reason_code: str | None,
) -> dict[str, Any]:
    """Mutates payload dict in place; returns same dict."""
    attr = v10_attribution_for_reason_code(reason_code)
    payload.update(attr)
    return payload


def rollup_gate_groups_from_payloads(rows: list[dict[str, Any]]) -> dict[str, int]:
    """rows = list of payload dicts from entry_rejected."""
    ct: dict[str, int] = {SETUP: 0, EXEC: 0, PORT: 0, "unknown": 0}
    for pl in rows:
        if not isinstance(pl, dict):
            continue
        g = str(pl.get("v10_gate_group") or "").strip()
        if g in ct:
            ct[g] += 1
        else:
            ct["unknown"] += 1
    return ct
