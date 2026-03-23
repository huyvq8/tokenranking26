#!/usr/bin/env python3
"""
Báo cáo coverage: mã gate thực tế trong decision_log vs penalty_engine.gates.

Usage (từ trading-lab-pro-v3):
  python scripts/report_gate_penalty_coverage.py
  python scripts/report_gate_penalty_coverage.py --json reports/gate_penalty_coverage.json
  python scripts/report_gate_penalty_coverage.py --log path/to/decision_log.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.observability.gate_penalty_coverage import build_penalty_coverage_report


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate / penalty config coverage từ decision_log")
    ap.add_argument("--log", type=Path, default=None, help="decision_log.jsonl (default data/decision_log.jsonl)")
    ap.add_argument("--json", type=Path, default=None, help="Ghi full report JSON ra file")
    ap.add_argument("--no-24h", action="store_true")
    ap.add_argument("--no-7d", action="store_true")
    args = ap.parse_args()
    rep = build_penalty_coverage_report(
        hours_24=not args.no_24h,
        hours_168=not args.no_7d,
        log_path=args.log,
    )
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {args.json}")
    for key in ("last_24h", "last_7d"):
        w = rep.get(key)
        if not isinstance(w, dict):
            continue
        print(f"\n=== {key} ===")
        print("seen_but_not_in_penalty_gates:", ", ".join(w.get("seen_but_not_in_penalty_gates") or []) or "(none)")
        print("context_seen_not_in_registry:", ", ".join(w.get("context_seen_not_in_registry") or []) or "(none)")
        print("in_penalty_gates_but_not_seen_in_window:", len(w.get("in_penalty_gates_but_not_seen_in_window") or []))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
