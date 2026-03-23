"""Map bot_edge_system_score to execution band + adjust min_signal / risk (anti-freeze §4)."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from core.profit.bot_edge_controller import BotEdgeDecision


def _pick_band_row(score: float, bands: list[dict[str, Any]]) -> dict[str, Any]:
    if not bands:
        return {"band": "normal", "min_signal_delta": 0.0, "risk_mult_scale": 1.0}
    s = float(score)
    eligible = [b for b in bands if s >= float(b.get("min_bot_edge_score", 0) or 0)]
    if not eligible:
        return dict(bands[-1])
    return max(eligible, key=lambda b: float(b.get("min_bot_edge_score", 0) or 0))


def apply_edge_slope_to_decision(
    decision: BotEdgeDecision,
    anti_freeze_cfg: dict[str, Any],
) -> BotEdgeDecision:
    if not anti_freeze_cfg.get("enabled", True):
        return replace(
            decision,
            execution_band="normal",
            anti_freeze_shadow_only=False,
        )
    es = anti_freeze_cfg.get("edge_slope") or {}
    if not es.get("enabled"):
        return replace(
            decision,
            execution_band="normal",
            anti_freeze_shadow_only=False,
        )
    bands = es.get("bands")
    if not isinstance(bands, list) or not bands:
        return replace(
            decision,
            execution_band="normal",
            anti_freeze_shadow_only=False,
        )
    row = _pick_band_row(float(decision.bot_edge_score), [b for b in bands if isinstance(b, dict)])
    band = str(row.get("band") or "normal")
    d_min = float(row.get("min_signal_delta", 0) or 0)
    rscale = float(row.get("risk_mult_scale", 1) or 1)
    base_min = float(decision.min_signal_score or 0)
    new_min = max(0.35, min(0.99, base_min + d_min))
    new_risk = max(0.05, float(decision.risk_multiplier or 1) * rscale)
    shadow = band == "shadow_only"
    if shadow:
        new_min = max(new_min, 0.99)
        new_risk = min(new_risk, float(decision.risk_multiplier or 1) * 0.25)
    return replace(
        decision,
        min_signal_score=new_min,
        risk_multiplier=new_risk,
        execution_band=band,
        anti_freeze_shadow_only=shadow,
    )
