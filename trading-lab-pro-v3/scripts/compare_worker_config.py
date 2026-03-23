#!/usr/bin/env python3
"""
So sánh cấu hình disk vs merge hiệu lực (giống Worker/Dashboard).

In JSON ra stdout; exit 1 nếu verification.alignment_ok = false.

Usage:
  python scripts/compare_worker_config.py
  python scripts/compare_worker_config.py --quiet   # chỉ in verification + hash
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.observability.worker_config_alignment import build_worker_config_alignment_report


def main() -> int:
    p = argparse.ArgumentParser(description="Worker vs disk profit config alignment check")
    p.add_argument("--quiet", action="store_true", help="Chỉ verification + hashes + paths")
    args = p.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    rep = build_worker_config_alignment_report()
    if args.quiet:
        fa = (rep.get("files") or {}).get("profit_active") or {}
        out = {
            "verification": rep.get("verification"),
            "hashes_subset_resolved_16": rep.get("hashes_subset_resolved_16"),
            "profit_active_file": fa,
            "profit_active_raw_sha256_16": (rep.get("files") or {}).get("profit_active_raw_sha256_16"),
            "experiment_labels": rep.get("experiment_labels"),
            "env_relevant": rep.get("env_relevant"),
        }
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    else:
        print(json.dumps(rep, indent=2, ensure_ascii=False, default=str))

    ok = bool((rep.get("verification") or {}).get("alignment_ok"))
    if not ok:
        print("\n[ERROR] alignment_ok is false — merge pipeline mismatch.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
