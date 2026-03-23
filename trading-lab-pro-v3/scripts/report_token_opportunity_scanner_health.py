#!/usr/bin/env python3
"""
Universe v9 + shortlist + execution funnel — chỉ đọc snapshot / JSONL / config.

Usage:
  python scripts/report_token_opportunity_scanner_health.py
  python scripts/report_token_opportunity_scanner_health.py --compact
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.observability.token_opportunity_scanner_health import build_token_opportunity_scanner_health_report


def main() -> int:
    p = argparse.ArgumentParser(description="Token opportunity scanner health (observability only)")
    p.add_argument("--compact", action="store_true", help="Bỏ latest_cycle_execution_summary (payload lớn)")
    p.add_argument(
        "--decision-log",
        type=Path,
        default=None,
        help="Đường dẫn decision_log.jsonl (mặc định data/decision_log.jsonl)",
    )
    args = p.parse_args()
    rep = build_token_opportunity_scanner_health_report(decision_log_path=args.decision_log)
    if args.compact:
        rep = dict(rep)
        rep.pop("latest_cycle_execution_summary", None)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
