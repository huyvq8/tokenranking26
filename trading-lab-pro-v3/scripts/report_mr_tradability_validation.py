#!/usr/bin/env python3
"""CLI: MR tradability post-fix validation (24h / 7d) from decision_log + DB."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.db import SessionLocal
from core.observability.mr_tradability_validation import build_mr_tradability_validation_report


def main() -> int:
    p = argparse.ArgumentParser(description="MR tradability validation report")
    p.add_argument("--portfolio", default="Paper Portfolio", help="Portfolio name in DB")
    p.add_argument(
        "--log",
        type=Path,
        default=None,
        help="Override decision_log.jsonl path (default: data/decision_log.jsonl)",
    )
    p.add_argument("--strategy", default="mean_reversion")
    p.add_argument("--json", action="store_true", help="Print full JSON report")
    args = p.parse_args()

    with SessionLocal() as db:
        rep = build_mr_tradability_validation_report(
            db,
            portfolio_name=args.portfolio,
            log_path=args.log,
            strategy_name=args.strategy,
        )
    if args.json:
        print(json.dumps(rep, indent=2, default=str))
        return 0

    print("MR tradability validation —", rep.get("generated_at_utc"))
    print("strategy:", rep.get("strategy_name"), "| portfolio:", rep.get("portfolio_name"))
    print(rep.get("cohort_note", ""))
    _fp = rep.get("config_fingerprint")
    print("\n--- Config fingerprint (current, report-time) ---")
    if _fp:
        print(json.dumps(_fp, indent=2, default=str))
    else:
        print("(unavailable — portfolio missing in DB or fingerprint build failed)")
    _ov = rep.get("overall_recommendation") or {}
    print("\n--- Advisory decision policy (overall) ---")
    print("status:", _ov.get("status"), "| source_window:", _ov.get("source_window"))
    print("advisory_only:", _ov.get("advisory_only"))
    for _r in _ov.get("reasons") or []:
        print("  -", _r)
    for _m in _ov.get("suggested_next_config_moves") or []:
        print("  move:", _m.get("action"))
        print("       ", _m.get("detail"))
        print("       ", _m.get("config_touch"))
    for wk, wv in (rep.get("windows") or {}).items():
        print(f"\n=== Window {wk} ({wv.get('hours')}h) ===")
        _ca = (wv or {}).get("compressor_attribution") or {}
        _tp = _ca.get("top_primary_compressor_stages") or []
        _tf = _ca.get("top_first_stage_below_tradable") or []
        if _tp or _tf:
            print("Compressor attribution (top stages):")
            print("  primary_compressor_stage:", json.dumps(_tp, default=str))
            print("  first_stage_below_tradable:", json.dumps(_tf, default=str))
        print("Counters:", json.dumps(wv.get("counters"), indent=2))
        for ck, cv in (wv.get("cohorts") or {}).items():
            print(f"  [{ck}]", json.dumps(cv, indent=2))
        gw = wv.get("guardrails") or []
        if gw:
            print("  Guardrails:")
            for g in gw:
                print("   ", g.get("level"), g.get("code"), "-", g.get("message"))
        else:
            print("  Guardrails: (none)")
        _rec = wv.get("recommendation") or {}
        print("  Recommendation status:", _rec.get("status"))
        for _r in _rec.get("reasons") or []:
            print("   ", _r)
        for _m in _rec.get("suggested_next_config_moves") or []:
            print("   move:", _m.get("action"), "—", (_m.get("detail") or "")[:120])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
