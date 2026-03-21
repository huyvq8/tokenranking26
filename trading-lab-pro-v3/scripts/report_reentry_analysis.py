#!/usr/bin/env python3
"""CLI report for Adaptive Re-entry analytics (decision_log + optional replay)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description="Re-entry analytics from decision_log.jsonl")
    parser.add_argument("--hours", type=float, default=24.0, help="Lookback window (default 24)")
    parser.add_argument(
        "--log",
        type=Path,
        default=None,
        help="Path to decision_log.jsonl (default: data/decision_log.jsonl)",
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Fetch 1h klines and estimate missed_continuation / revenge_prevention (slow)",
    )
    parser.add_argument("--replay-max", type=int, default=50, help="Max block rows to replay")
    parser.add_argument(
        "--db-strict",
        action="store_true",
        help="Join DB for allow_strict win rate (Paper Portfolio)",
    )
    args = parser.parse_args()

    fetch = None
    if args.replay:
        from core.market_data.client import get_klines_1h

        fetch = lambda sym, lim: get_klines_1h(sym, limit=lim)

    from core.observability.reentry_analytics import build_reentry_report

    if args.db_strict:
        from sqlalchemy import select

        from core.db import SessionLocal
        from core.portfolio.models import Portfolio

        with SessionLocal() as session:
            port = session.scalar(select(Portfolio).where(Portfolio.name == "Paper Portfolio"))
            pid = int(port.id) if port else None
            report = build_reentry_report(
                hours=args.hours,
                log_path=args.log,
                db=session,
                portfolio_id=pid,
                fetch_klines=fetch,
                replay_max=args.replay_max,
            )
    else:
        report = build_reentry_report(
            hours=args.hours,
            log_path=args.log,
            fetch_klines=fetch,
            replay_max=args.replay_max,
        )

    print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
