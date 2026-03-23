"""
Exit policy effectiveness: wins without TP hit, BE/lock move counts, TP realism (open vs close).

  python scripts/report_exit_policy_effectiveness.py [--hours 168] [--portfolio-id N]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from sqlalchemy import select

from core.db import SessionLocal
from core.portfolio.models import Trade
from core.risk.execution_kpi import parse_execution_kpi_json


def _parse_ts(t: object) -> datetime | None:
    if t is None:
        return None
    if isinstance(t, datetime):
        return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description="Exit policy effectiveness from trades + KPI JSON.")
    ap.add_argument("--hours", type=float, default=168.0)
    ap.add_argument("--portfolio-id", type=int, default=None)
    args = ap.parse_args()
    cut = datetime.now(timezone.utc) - timedelta(hours=float(args.hours))
    with SessionLocal() as db:
        q = select(Trade).where(Trade.action == "close", Trade.created_at >= cut.replace(tzinfo=None))
        if args.portfolio_id is not None:
            q = q.where(Trade.portfolio_id == int(args.portfolio_id))
        closes = list(db.scalars(q))

    win_no_tp = defaultdict(int)
    by_strat = defaultdict(lambda: {"n": 0, "win": 0, "tp": 0, "sum_realized_pct": 0.0})
    move_be = 0
    move_lock = 0
    tp_realism: list[float] = []

    for t in closes:
        kpi = parse_execution_kpi_json(getattr(t, "execution_kpi_json", None)) or {}
        ep = kpi.get("exit_policy") or {}
        tp_pct_entry = ep.get("tp_pct_at_entry")
        strat = (t.strategy_name or "?").strip()
        rd = (kpi.get("exit_reason_detail") or "").strip()
        rp = kpi.get("realized_pct_at_close")
        by_strat[strat]["n"] += 1
        if (t.pnl_usd or 0) > 0:
            by_strat[strat]["win"] += 1
            if rd == "tp":
                by_strat[strat]["tp"] += 1
            elif rd in ("", "unknown") and "tp" not in (t.note or "").lower():
                win_no_tp[strat] += 1
        if isinstance(rp, (int, float)) and tp_pct_entry is not None:
            try:
                tp_realism.append(float(tp_pct_entry) - float(rp))
            except (TypeError, ValueError):
                pass

    # decision_log move_sl would require JSONL scan — optional extension
    rep = {
        "window_hours": float(args.hours),
        "close_trades": len(closes),
        "wins_without_tp_detail_in_kpi_by_strategy": dict(win_no_tp),
        "by_strategy": dict(by_strat),
        "tp_realism_mean_entry_minus_realized_pct": (
            sum(tp_realism) / len(tp_realism) if tp_realism else None
        ),
        "note": "Enable exit_policy + execution_kpi exit_policy on opens for richer samples.",
    }
    print(json.dumps(rep, indent=2, default=str))


if __name__ == "__main__":
    main()
