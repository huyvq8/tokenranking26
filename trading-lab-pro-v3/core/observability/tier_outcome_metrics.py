"""Penalty tier at entry → closed trade outcomes (DB). Shared by scripts + dashboard."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.portfolio.models import Portfolio, Position, Trade


def _tier_from_position(pos: Position | None) -> str:
    if pos is None:
        return "unknown"
    raw = getattr(pos, "thesis_metadata_json", None) or "{}"
    try:
        meta = json.loads(raw) if isinstance(raw, str) else {}
    except Exception:
        meta = {}
    t = meta.get("penalty_tier_at_entry")
    if t in ("A", "B", "C", "D"):
        return str(t)
    if meta.get("exploration_slot") and t is None:
        return "C?"
    return "legacy_none"


def _fast_stop(open_t: Trade | None, close_t: Trade, fast_minutes: float) -> bool:
    if open_t is None or close_t is None:
        return False
    oa = getattr(open_t, "created_at", None)
    ca = getattr(close_t, "created_at", None)
    if not oa or not ca:
        return False
    try:
        if oa.tzinfo is None:
            oa = oa.replace(tzinfo=timezone.utc)
        if ca.tzinfo is None:
            ca = ca.replace(tzinfo=timezone.utc)
        hold_m = (ca - oa).total_seconds() / 60.0
    except Exception:
        return False
    if hold_m >= fast_minutes:
        return False
    cs = (close_t.close_source or "").strip()
    note = (close_t.note or "").lower()
    return cs == "sl_hit" or "sl" in note


def _agg(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"n": 0}
    n = len(rows)
    wins = sum(1 for x in rows if x["win"])
    rs = [x["realized_r"] for x in rows if x["realized_r"] is not None]
    fs = sum(1 for x in rows if x["fast_stop"])
    return {
        "n": n,
        "win_rate": round(wins / n, 4) if n else None,
        "avg_pnl_usd": round(sum(x["pnl_usd"] for x in rows) / n, 4),
        "avg_realized_r": round(sum(rs) / len(rs), 4) if rs else None,
        "fast_stopout_count": fs,
        "fast_stopout_rate": round(fs / n, 4) if n else None,
    }


def tier_outcome_summary(
    db: Session,
    *,
    portfolio_name: str,
    hours: float = 168.0,
    fast_stop_minutes: float = 15.0,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    cut = now - timedelta(hours=max(1.0, hours))
    cut_naive = cut.replace(tzinfo=None)
    port = db.scalar(select(Portfolio).where(Portfolio.name == portfolio_name))
    if port is None:
        return {"error": f"portfolio_not_found: {portfolio_name!r}"}

    closes = list(
        db.scalars(
            select(Trade)
            .where(
                Trade.portfolio_id == port.id,
                Trade.action == "close",
                Trade.created_at >= cut_naive,
            )
            .order_by(Trade.created_at.desc())
            .limit(2000)
        )
    )

    by_tier: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ct in closes:
        pos = db.get(Position, ct.position_id) if ct.position_id else None
        tier = _tier_from_position(pos)
        op = None
        if ct.position_id:
            op = db.scalar(
                select(Trade).where(
                    Trade.position_id == ct.position_id,
                    Trade.action == "open",
                )
            )
        pnl = float(ct.pnl_usd or 0)
        r = ct.realized_r_multiple
        r_f = float(r) if r is not None else None
        by_tier[tier].append(
            {
                "pnl_usd": pnl,
                "win": pnl > 0,
                "realized_r": r_f,
                "fast_stop": _fast_stop(op, ct, fast_stop_minutes),
            }
        )

    return {
        "portfolio": portfolio_name,
        "hours": hours,
        "cut_utc": cut.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fast_stop_minutes": fast_stop_minutes,
        "by_tier": {k: _agg(v) for k, v in sorted(by_tier.items())},
        "note": "legacy_none = trước khi ghi penalty_tier_at_entry; C? = exploration_slot không tier.",
    }
