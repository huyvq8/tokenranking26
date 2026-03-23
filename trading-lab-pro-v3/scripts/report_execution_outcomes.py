"""
CLI: execution path outcomes from closed trades (execution_kpi_json on Trade rows).

  python scripts/report_execution_outcomes.py [--hours 168] [--portfolio-id N]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from core.db import SessionLocal, ensure_trades_execution_kpi_json_column, ensure_trades_risk_metadata_columns
from core.observability.execution_outcome_report import build_execution_outcome_report


def main() -> None:
    p = argparse.ArgumentParser(description="Report execution-path outcomes from DB close trades.")
    p.add_argument("--hours", type=float, default=168.0, help="Lookback window (default 7d).")
    p.add_argument("--portfolio-id", type=int, default=None, help="Optional portfolio filter.")
    p.add_argument("--fast-hold-hours", type=float, default=2.0, help="Fast stopout max hold hours.")
    p.add_argument("--fast-r", type=float, default=-0.35, help="Fast stopout R threshold when not sl_hit.")
    args = p.parse_args()
    ensure_trades_risk_metadata_columns()
    ensure_trades_execution_kpi_json_column()
    with SessionLocal() as db:
        rep = build_execution_outcome_report(
            db,
            window_hours=float(args.hours),
            portfolio_id=args.portfolio_id,
            fast_stopout_max_hold_hours=float(args.fast_hold_hours),
            fast_stopout_r_threshold=float(args.fast_r),
        )
    print(json.dumps(rep, indent=2, default=str))


if __name__ == "__main__":
    main()
