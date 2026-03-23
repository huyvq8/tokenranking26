"""
Closed-trade outcomes sliced by execution_kpi (strict/soft, bypass, rescue, priority tier).
Uses Trade rows: execution_kpi_json copied from open → close (see core.risk.execution_kpi).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.risk.execution_kpi import parse_execution_kpi_json
from core.portfolio.models import Position, Trade


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _row_dt(t: Trade) -> datetime | None:
    ca = getattr(t, "created_at", None)
    if ca is None:
        return None
    if ca.tzinfo is None:
        return ca.replace(tzinfo=timezone.utc)
    return ca.astimezone(timezone.utc)


def _pos_opened_dt(pos: Position | None) -> datetime | None:
    if pos is None:
        return None
    oa = getattr(pos, "opened_at", None)
    if oa is None:
        return None
    if oa.tzinfo is None:
        return oa.replace(tzinfo=timezone.utc)
    return oa.astimezone(timezone.utc)


@dataclass
class _SliceAgg:
    n: int = 0
    wins: int = 0
    sum_pnl: float = 0.0
    sum_r: float = 0.0
    r_n: int = 0
    fast_stopout_n: int = 0

    def add(
        self,
        *,
        pnl: float,
        r: float | None,
        fast_so: bool,
    ) -> None:
        self.n += 1
        self.sum_pnl += float(pnl)
        if float(pnl) > 0:
            self.wins += 1
        if r is not None:
            self.sum_r += float(r)
            self.r_n += 1
        if fast_so:
            self.fast_stopout_n += 1

    def to_dict(self) -> dict[str, Any]:
        wr = (self.wins / self.n * 100.0) if self.n else None
        return {
            "n": self.n,
            "win_rate_pct": round(wr, 3) if wr is not None else None,
            "avg_pnl_usd": round(self.sum_pnl / self.n, 6) if self.n else None,
            "avg_r": round(self.sum_r / self.r_n, 6) if self.r_n else None,
            "r_sample_n": self.r_n,
            "fast_stopout_n": self.fast_stopout_n,
            "fast_stopout_rate_pct": round(self.fast_stopout_n / self.n * 100.0, 3) if self.n else None,
        }


def _is_fast_stopout(
    *,
    close_source: str | None,
    hold_hours: float | None,
    max_hold_hours: float,
    realized_r: float | None,
    r_threshold: float,
) -> bool:
    cs = (close_source or "").strip().lower()
    slish = cs in ("sl_hit", "stop_loss", "stop")
    if hold_hours is None:
        return False
    if hold_hours > max_hold_hours:
        return False
    if slish:
        return True
    if realized_r is not None and float(realized_r) <= r_threshold:
        return True
    return False


def build_execution_outcome_report(
    db: Session,
    *,
    window_hours: float = 168.0,
    portfolio_id: int | None = None,
    fast_stopout_max_hold_hours: float = 2.0,
    fast_stopout_r_threshold: float = -0.35,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    Aggregate full closes (action=close) in the window. Partial closes are excluded from path WR
    to avoid double-counting; use full close rows only.
    """
    tnow = now or _utcnow()
    cutoff = tnow - timedelta(hours=float(window_hours))

    stmt = (
        select(Trade, Position)
        .join(Position, Trade.position_id == Position.id)
        .where(
            Trade.action == "close",
        )
    )
    if portfolio_id is not None:
        stmt = stmt.where(Trade.portfolio_id == int(portfolio_id))

    rows = list(db.execute(stmt))

    strict = _SliceAgg()
    soft = _SliceAgg()
    cooldown_bypass = _SliceAgg()
    rescue = _SliceAgg()
    tier_normal = _SliceAgg()
    tier_strong = _SliceAgg()
    tier_top = _SliceAgg()
    tier_unknown = _SliceAgg()
    all_closed = _SliceAgg()

    for close_t, pos in rows:
        cdt = _row_dt(close_t)
        if cdt is None or cdt < cutoff:
            continue
        kpi = parse_execution_kpi_json(getattr(close_t, "execution_kpi_json", None)) or {}
        pnl = float(close_t.pnl_usd or 0.0)
        r = getattr(close_t, "realized_r_multiple", None)
        r_f = float(r) if r is not None else None
        odt = _pos_opened_dt(pos)
        hold_h = None
        if odt is not None and cdt is not None:
            hold_h = (cdt - odt).total_seconds() / 3600.0
        fso = _is_fast_stopout(
            close_source=getattr(close_t, "close_source", None),
            hold_hours=hold_h,
            max_hold_hours=float(fast_stopout_max_hold_hours),
            realized_r=r_f,
            r_threshold=float(fast_stopout_r_threshold),
        )
        all_closed.add(pnl=pnl, r=r_f, fast_so=fso)

        pass_tier = str(kpi.get("entry_timing_pass_tier") or "strict")
        if pass_tier == "soft":
            soft.add(pnl=pnl, r=r_f, fast_so=fso)
        else:
            strict.add(pnl=pnl, r=r_f, fast_so=fso)

        if kpi.get("cooldown_policy_bypass"):
            cooldown_bypass.add(pnl=pnl, r=r_f, fast_so=fso)
        if kpi.get("tradability_rescue_applied"):
            rescue.add(pnl=pnl, r=r_f, fast_so=fso)

        tier = str(kpi.get("execution_priority_tier") or "normal").strip().lower()
        if tier == "top_priority":
            tier_top.add(pnl=pnl, r=r_f, fast_so=fso)
        elif tier == "strong":
            tier_strong.add(pnl=pnl, r=r_f, fast_so=fso)
        elif tier == "normal":
            tier_normal.add(pnl=pnl, r=r_f, fast_so=fso)
        else:
            tier_unknown.add(pnl=pnl, r=r_f, fast_so=fso)

    return {
        "window_hours": float(window_hours),
        "generated_at_utc": tnow.isoformat(),
        "portfolio_id_filter": portfolio_id,
        "fast_stopout_params": {
            "max_hold_hours": float(fast_stopout_max_hold_hours),
            "r_threshold": float(fast_stopout_r_threshold),
            "note": "Fast stopout = hold <= max_hold_hours AND (sl_hit close_source OR realized_r <= r_threshold).",
        },
        "all_full_closes": all_closed.to_dict(),
        "by_entry_timing_pass": {
            "strict": strict.to_dict(),
            "soft": soft.to_dict(),
        },
        "by_flag": {
            "cooldown_policy_bypass": cooldown_bypass.to_dict(),
            "tradability_rescue": rescue.to_dict(),
        },
        "by_execution_priority_tier": {
            "normal": tier_normal.to_dict(),
            "strong": tier_strong.to_dict(),
            "top_priority": tier_top.to_dict(),
            "other": tier_unknown.to_dict(),
        },
        "note": "Slices are non-exclusive (bypass/rescue overlap strict/soft). Only action=close rows.",
    }


__all__ = ["build_execution_outcome_report"]
