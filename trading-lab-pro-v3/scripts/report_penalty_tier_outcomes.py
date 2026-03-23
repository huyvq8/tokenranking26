#!/usr/bin/env python3
"""
Outcome theo penalty tier tại mở lệnh (thesis_metadata_json.penalty_tier_at_entry):
win rate, avg R, fast-stopout proxy — so A vs B vs C.

Cần DB có position mở sau khi patch ghi penalty_tier_at_entry.

Usage:
  python scripts/report_penalty_tier_outcomes.py
  python scripts/report_penalty_tier_outcomes.py --portfolio "Paper Portfolio" --hours 168
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy.orm import Session

from core.db import SessionLocal
from core.observability.tier_outcome_metrics import tier_outcome_summary


def run_report(
    db: Session,
    *,
    portfolio_name: str,
    hours: float,
    fast_stop_minutes: float,
) -> dict:
    rep = tier_outcome_summary(
        db,
        portfolio_name=portfolio_name,
        hours=hours,
        fast_stop_minutes=fast_stop_minutes,
    )
    if "error" in rep:
        return rep
    return {
        **rep,
        "note": "tier legacy_none = mở trước khi ghi penalty_tier_at_entry; C? = exploration_slot không tier.",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--portfolio", default="Paper Portfolio")
    ap.add_argument("--hours", type=float, default=168.0)
    ap.add_argument("--fast-stop-minutes", type=float, default=15.0)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()
    with SessionLocal() as db:
        rep = run_report(
            db,
            portfolio_name=args.portfolio,
            hours=args.hours,
            fast_stop_minutes=args.fast_stop_minutes,
        )
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
