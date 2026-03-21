#!/usr/bin/env python3
"""
Chẩn đoán expectancy / MAE-MFE / TP vs thực tế — đọc DB Paper Portfolio.
Chạy: python scripts/diagnose_expectancy.py [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import settings
from core.db import SessionLocal
from core.portfolio.models import Portfolio, Position, Trade


def _hold_minutes(opened_at, closed_at) -> float | None:
    if not opened_at or not closed_at:
        return None
    try:
        dt0 = opened_at if opened_at.tzinfo else opened_at.replace(tzinfo=timezone.utc)
        dt1 = closed_at if closed_at.tzinfo else closed_at.replace(tzinfo=timezone.utc)
        return (dt1 - dt0).total_seconds() / 60.0
    except Exception:
        return None


def _pct_move(entry: float, price: float, side: str) -> float:
    if entry <= 0:
        return 0.0
    if (side or "").lower() == "short":
        return (entry - price) / entry * 100.0
    return (price - entry) / entry * 100.0


def run_diagnosis(db: Session, portfolio_name: str = "Paper Portfolio", limit: int = 2000) -> dict:
    port = db.scalar(select(Portfolio).where(Portfolio.name == portfolio_name))
    if not port:
        return {"error": f"portfolio {portfolio_name!r} not found"}

    closes = list(
        db.scalars(
            select(Trade)
            .where(Trade.portfolio_id == port.id, Trade.action == "close")
            .order_by(Trade.created_at.desc())
            .limit(limit)
        )
    )

    loss_under_5m = 0
    loss_under_15m = 0
    adverse_pct_losses: list[float] = []
    favorable_pct_wins: list[float] = []
    tp_dist_pct: list[float] = []
    realized_exc_pct: list[float] = []
    heatmap: dict[str, dict[str, dict[str, dict[str, float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(lambda: {"n": 0, "sum_pnl": 0.0, "wins": 0}))
    )

    for t in closes:
        pos = db.get(Position, t.position_id) if t.position_id else None
        entry = float(getattr(pos, "entry_price", 0) or 0) if pos else 0.0
        side = (t.side or pos.side if pos else t.side) or "long"
        pnl = float(t.pnl_usd or 0)
        hm = _hold_minutes(getattr(pos, "opened_at", None), t.created_at)

        if hm is not None:
            if pnl < 0 and hm < 5:
                loss_under_5m += 1
            if pnl < 0 and hm < 15:
                loss_under_15m += 1

        if pos and entry > 0:
            tp = pos.take_profit
            try:
                tp_f = float(tp) if tp is not None else None
            except (TypeError, ValueError):
                tp_f = None
            exit_p = float(t.price or 0)
            mv = _pct_move(entry, exit_p, side)
            if pnl < 0 and mv < 0:
                adverse_pct_losses.append(abs(mv))
            elif pnl > 0 and mv > 0:
                favorable_pct_wins.append(mv)
            if tp_f:
                if side.lower() == "long":
                    tp_d = (tp_f - entry) / entry * 100.0
                else:
                    tp_d = (entry - tp_f) / entry * 100.0
                tp_dist_pct.append(abs(tp_d))
                if side.lower() == "short":
                    rex = max(0.0, (entry - exit_p) / entry * 100.0)
                else:
                    rex = max(0.0, (exit_p - entry) / entry * 100.0)
                realized_exc_pct.append(rex)

        strat = (pos.strategy_name if pos else None) or "?"
        reg = (getattr(pos, "entry_regime", None) if pos else None) or "unknown"
        sym = t.symbol or "?"
        cell = heatmap[strat][reg][sym]
        cell["n"] += 1
        cell["sum_pnl"] += pnl
        if pnl > 0:
            cell["wins"] += 1

    def avg(xs: list[float]) -> float | None:
        return round(sum(xs) / len(xs), 4) if xs else None

    out = {
        "portfolio": portfolio_name,
        "sample_closed_trades": len(closes),
        "losses_under_5m": loss_under_5m,
        "losses_under_15m": loss_under_15m,
        "avg_adverse_move_pct_on_losses": avg(adverse_pct_losses),
        "avg_favorable_move_pct_on_wins": avg(favorable_pct_wins),
        "note_mae_mfe": "Proxy from exit vs entry only (no path); intraday MAE/MFE cần tick/intra-bar.",
        "avg_tp_distance_pct": avg(tp_dist_pct),
        "avg_realized_favorable_excursion_pct": avg(realized_exc_pct),
        "heatmap_strategy_regime_symbol": {
            s: {
                r: {
                    sym: {
                        **cell,
                        "expectancy_usd_per_trade": round(cell["sum_pnl"] / cell["n"], 4) if cell["n"] else 0,
                    }
                    for sym, cell in rm.items()
                }
                for r, rm in m.items()
            }
            for s, m in heatmap.items()
        },
        "database_url_hint": (settings.database_url or "")[:80],
    }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=str, default="", help="Write full JSON report to path")
    ap.add_argument("--limit", type=int, default=2000)
    args = ap.parse_args()
    with SessionLocal() as db:
        rep = run_diagnosis(db, limit=args.limit)
    lines = [
        f"Closed trades (sample): {rep.get('sample_closed_trades', 0)}",
        f"Losses under 5m: {rep.get('losses_under_5m')}",
        f"Losses under 15m: {rep.get('losses_under_15m')}",
        f"Avg adverse move % on losses (exit-based proxy): {rep.get('avg_adverse_move_pct_on_losses')}",
        f"Avg favorable move % on wins (exit-based proxy): {rep.get('avg_favorable_move_pct_on_wins')}",
        f"Avg TP distance %: {rep.get('avg_tp_distance_pct')}",
        f"Avg realized favorable excursion %: {rep.get('avg_realized_favorable_excursion_pct')}",
    ]
    print("\n".join(lines))
    if args.json:
        Path(args.json).write_text(json.dumps(rep, indent=2), encoding="utf-8")
        print(f"Wrote {args.json}")


if __name__ == "__main__":
    main()
