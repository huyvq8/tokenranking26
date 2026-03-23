#!/usr/bin/env python3
"""
Chạy skeleton Phase 3 độc lập (không worker). Mặc định dry-run.

Usage:
  python scripts/run_gate_tuning_phase3_once.py
  python scripts/run_gate_tuning_phase3_once.py --apply --review
  python scripts/run_gate_tuning_phase3_once.py --apply --live
  python scripts/run_gate_tuning_phase3_once.py --rollback-id <proposal_id> --live --reason "test"

Không auto-schedule; không import cycle.py.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.observability.gate_tuning_phase3_apply_runner import run_apply_once
from core.observability.gate_tuning_phase3_review_runner import run_review_once
from core.observability.gate_tuning_phase3_rollback import run_rollback_once


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate tuning Phase 3 — skeleton runners (dry-run default)")
    ap.add_argument("--apply", action="store_true", help="Chạy apply runner")
    ap.add_argument("--review", action="store_true", help="Chạy review runner")
    ap.add_argument("--proposal-id", default=None, help="Apply: cố định proposal_id")
    ap.add_argument("--rollback-id", default=None, help="Rollback proposal_id (status phải applied)")
    ap.add_argument("--reason", default="", help="Rollback reason")
    ap.add_argument(
        "--live",
        action="store_true",
        help="CẢNH BÁO: cho phép ghi store (apply/rollback). Mặc định dry-run.",
    )
    args = ap.parse_args()
    dry = not args.live
    out: dict = {"dry_run": dry}

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if args.rollback_id:
        out["rollback"] = run_rollback_once(proposal_id=args.rollback_id, dry_run=dry, reason=args.reason)
    if args.apply:
        out["apply"] = run_apply_once(dry_run=dry, proposal_id=args.proposal_id)
    if args.review:
        out["review"] = run_review_once(dry_run=dry)
    if not args.apply and not args.review and not args.rollback_id:
        out["apply"] = run_apply_once(dry_run=True, proposal_id=args.proposal_id)
        out["review"] = run_review_once(dry_run=True)
        out["hint"] = "Mặc định: apply+review dry-run. Thêm --apply/--review/--rollback-id hoặc --live khi cần."

    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
