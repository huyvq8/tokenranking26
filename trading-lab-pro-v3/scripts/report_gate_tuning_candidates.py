#!/usr/bin/env python3
"""
Chạy gate tuning engine (Phase 2 scoring, recommend_only) — JSON + optional persist storage/gate_tuning_store.json.

In: ranking + follow-up coverage + score_components + proposals (why_now, confidence).

Usage:
  python scripts/report_gate_tuning_candidates.py
  python scripts/report_gate_tuning_candidates.py --hours 48 --no-persist
  python scripts/report_gate_tuning_candidates.py --json reports/gate_tuning_candidates.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.observability.gate_tuning_engine import run_gate_tuning_cycle


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--no-persist", action="store_true", help="Không append proposals vào store")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()
    out = run_gate_tuning_cycle(
        hours=args.hours,
        persist_proposals=not args.no_persist,
    )
    props = out.get("proposals_this_run") or []
    summary = {
        "why_now_run": out.get("why_now_run"),
        "top_ranked": (out.get("ranking_top") or [])[:5],
        "proposals_top5": props[:5],
        "proposal_score_breakdown": [
            {
                "gate_code": p.get("gate_code"),
                "overblocking_score": p.get("overblocking_score"),
                "score_components": p.get("score_components"),
                "proposal_confidence": p.get("proposal_confidence"),
                "sample_size": p.get("sample_size"),
                "followup_coverage": p.get("followup_coverage"),
                "why_now": p.get("why_now"),
                "reason_summary": p.get("reason_summary"),
            }
            for p in props[:5]
        ],
    }
    out_with = {**out, "report_summary": summary}
    text = json.dumps(out_with, indent=2, ensure_ascii=False)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text, encoding="utf-8")
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
