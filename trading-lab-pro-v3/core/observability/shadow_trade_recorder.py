"""
Shadow candidate logging (anti-freeze §9) — optional; gated by config.
"""
from __future__ import annotations

from typing import Any

from core.observability.anti_freeze_metrics import load_anti_freeze_config


def log_shadow_candidate(
    *,
    symbol: str,
    strategy_name: str,
    side: str,
    entry_price: float | None,
    stop_loss: float | None,
    take_profit: float | None,
    reason: str,
    extra: dict[str, Any] | None = None,
) -> None:
    cfg = load_anti_freeze_config()
    sm = cfg.get("shadow_mode") or {}
    if not cfg.get("enabled", True) or not sm.get("enabled"):
        return
    try:
        from core.observability.decision_log import log_decision

        pl = {
            "side": side,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "reason": reason[:300],
            **(extra or {}),
        }
        log_decision(
            "shadow_candidate",
            pl,
            symbol=symbol,
            strategy_name=strategy_name or "",
            reason_code="SHADOW_CANDIDATE",
        )
    except Exception:
        pass
