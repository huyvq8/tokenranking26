"""
Penalty-based tiering (anti-freeze §2): gate → pass | soft_fail + penalty | hard_fail.
Config: anti_freeze.v1.json → penalty_engine.gates
"""
from __future__ import annotations

from typing import Any, Literal

GateMode = Literal["hard", "soft", "pass"]


def tier_from_final_score(final_score: float) -> str:
    """§2 mapping: A open normal, B reduced, C shadow/delay, D reject."""
    if final_score >= 0.6:
        return "A"
    if final_score >= 0.5:
        return "B"
    if final_score >= 0.4:
        return "C"
    return "D"


def accumulate_penalties(
    base_score: float,
    penalty_items: list[tuple[str, float]],
) -> dict[str, Any]:
    s = 0.0
    reasons: list[str] = []
    for name, delta in penalty_items:
        try:
            d = float(delta)
        except (TypeError, ValueError):
            continue
        s += d
        reasons.append(f"{name}:{d:.4f}")
    final_score = max(0.0, min(1.0, float(base_score) + s))
    return {
        "base_score": float(base_score),
        "penalty_sum": round(s, 4),
        "final_score": round(final_score, 4),
        "tier": tier_from_final_score(final_score),
        "penalty_reasons": reasons,
    }


def load_penalty_engine_config(anti_freeze_root: dict[str, Any] | None = None) -> dict[str, Any]:
    from core.observability.anti_freeze_metrics import load_anti_freeze_config

    root = anti_freeze_root if anti_freeze_root is not None else load_anti_freeze_config()
    pe = root.get("penalty_engine") if isinstance(root, dict) else None
    return pe if isinstance(pe, dict) else {}


def _gate_aliases() -> dict[str, str]:
    """Map emitted reason_code → config key in penalty_engine.gates."""
    return {
        "ENTRY_EXTENDED_ABOVE_MID": "ENTRY_LATE_EXTENSION",
    }


def resolve_gate_mode_and_penalty_core(reason_code: str, pe_cfg: dict[str, Any]) -> tuple[GateMode, float]:
    """
    Config-only resolution; does not merge Phase 3 runtime penalty overlay (use when computing base penalty).
    """
    if not pe_cfg.get("enabled"):
        return "hard", 0.0
    rc = (reason_code or "").strip()
    if not rc:
        return "hard", 0.0
    gates = pe_cfg.get("gates") if isinstance(pe_cfg.get("gates"), dict) else {}
    key = rc
    if key not in gates:
        key = _gate_aliases().get(rc, rc)
    row = gates.get(key)
    if not isinstance(row, dict):
        return "hard", 0.0
    mode = str(row.get("mode", "hard") or "hard").strip().lower()
    if mode not in ("hard", "soft", "pass"):
        mode = "hard"
    try:
        pen = float(row.get("penalty", 0) or 0)
    except (TypeError, ValueError):
        pen = 0.0
    if mode == "pass":
        return "pass", 0.0
    if mode == "soft":
        return "soft", pen
    return "hard", 0.0


def resolve_gate_mode_and_penalty(reason_code: str, pe_cfg: dict[str, Any]) -> tuple[GateMode, float]:
    """
    When penalty_engine.enabled is False, caller should treat all failures as hard before calling this.
    When enabled and code missing from gates: default hard (safe).
    Merges Phase 3 `gate_tuning_phase3_overrides` penalty overlay when mode is soft.
    """
    mode, pen = resolve_gate_mode_and_penalty_core(reason_code, pe_cfg)
    if mode != "soft" or not pe_cfg.get("enabled"):
        return mode, pen
    try:
        from core.observability.gate_tuning_phase3_override import active_penalty_override_for_gate

        rc = (reason_code or "").strip()
        gates = pe_cfg.get("gates") if isinstance(pe_cfg.get("gates"), dict) else {}
        key = rc if rc in gates else _gate_aliases().get(rc, rc)
        ov = active_penalty_override_for_gate(key)
        if ov is not None:
            return "soft", float(ov)
    except Exception:
        pass
    return mode, pen
