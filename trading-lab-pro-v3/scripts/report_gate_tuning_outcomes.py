#!/usr/bin/env python3
"""
Đọc storage/gate_tuning_store.json — proposals gần đây + tổng hợp confidence / lặp gate.

Usage:
  python scripts/report_gate_tuning_outcomes.py
  python scripts/report_gate_tuning_outcomes.py --limit 30
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from collections import Counter

from core.observability.gate_tuning_store import load_store


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=25)
    args = ap.parse_args()
    st = load_store()
    props = list(st.get("proposals") or [])
    tail = props[-max(1, args.limit) :]
    conf_c = Counter()
    gate_c = Counter()
    for p in props:
        c = str(p.get("proposal_confidence") or p.get("confidence") or "unknown")
        conf_c[c] += 1
        gate_c[str(p.get("gate_code") or "")] += 1
    out = {
        "version": st.get("version"),
        "proposal_count_total": len(props),
        "recent_proposals": tail,
        "confidence_distribution": dict(conf_c),
        "proposal_counts_by_gate": {k: v for k, v in gate_c.most_common(15) if k},
        "note": "Phase 2 fields: score_components, followup_coverage, proposal_confidence. TTL/outcome khi auto-apply.",
    }
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
