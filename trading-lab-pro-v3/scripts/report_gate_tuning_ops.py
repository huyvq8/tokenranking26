#!/usr/bin/env python3
"""
Ops summary Phase 3 prep: active applies, pending review, recent rolled_back / confirmed_good.
Đọc cùng logic status như engine (gate_tuning_lifecycle).

Usage:
  python scripts/report_gate_tuning_ops.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.observability.gate_tuning_lifecycle import ops_summary_from_proposals, proposal_effective_status
from core.observability.gate_tuning_phase3_config import load_gate_tuning_phase3_config
from core.observability.gate_tuning_store import load_store


def _slim(p: dict) -> dict:
    return {
        "proposal_id": p.get("proposal_id"),
        "gate_code": p.get("gate_code"),
        "status": proposal_effective_status(p),
        "stored_at": p.get("stored_at"),
        "reason_summary": (p.get("reason_summary") or "")[:100] or None,
    }


def main() -> int:
    st = load_store()
    props = list(st.get("proposals") or [])
    cfg = load_gate_tuning_phase3_config()
    rr = cfg.get("rollback_rules") or {}
    raw = ops_summary_from_proposals(
        props,
        min_review_minutes_after_apply=float(rr.get("min_review_minutes_after_apply", 45)),
    )
    out = {
        "counts": raw["counts"],
        "active_applies": [_slim(p) for p in raw["active_applies"]],
        "pending_review": [_slim(p) for p in raw["pending_review"]],
        "recent_rolled_back": [_slim(p) for p in raw["recent_rolled_back"]],
        "recent_confirmed_good": [_slim(p) for p in raw["recent_confirmed_good"]],
    }
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
