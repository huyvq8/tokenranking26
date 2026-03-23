#!/usr/bin/env python3
"""
Đọc nhanh tier resolver + tier_resolved từ decision_log (không cần dashboard).

Mặc định in tóm tắt 24h (tier_resolved, tier_resolver_eval, denied reasons, strategy×tier, histogram).
Dùng sau pass resolver để kiểm tra strong/top có "sống" và funnel có khớp kỳ vọng.

Usage:
  python scripts/report_tier_resolver_diagnostics.py
  python scripts/report_tier_resolver_diagnostics.py --hours 48
  python scripts/report_tier_resolver_diagnostics.py --json
  python scripts/report_tier_resolver_diagnostics.py --decision-log path/to/decision_log.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.observability.execution_funnel_report import build_execution_funnel_report


def _print_summary(rep: dict, *, max_cross: int) -> None:
    ar = rep.get("execution_policy_activation_rollups") or {}
    trd = ar.get("tier_resolver_diagnostics") or {}
    cov = trd.get("tier_resolver_input_coverage") or {}

    print("=== tier_resolved (phase=tier_resolved, sau SL/TP) ===")
    tr_counts = {x.get("tier"): x.get("count", 0) for x in (ar.get("tier_resolved_counts") or [])}
    for t in ("normal", "strong", "top_priority"):
        print(f"  {t}: {int(tr_counts.get(t, 0))}")

    print("\n=== tier_resolver_eval (phase=tier_resolver_eval, lúc resolve tier) ===")
    ev_n = int(cov.get("events_n", 0) or 0)
    print(f"  events_n: {ev_n}")
    by_t = {x.get("tier"): x.get("count", 0) for x in (trd.get("by_resolved_tier") or [])}
    for t in ("normal", "strong", "top_priority"):
        print(f"  {t}: {int(by_t.get(t, 0))}")

    print("\n=== strong_denied_by_reason (từ tier_resolver_eval) ===")
    for r in (trd.get("strong_denied_by_reason") or [])[:12]:
        print(f"  {r.get('reason')}: {r.get('count')}")

    print("\n=== top_priority_denied_by_reason (từ tier_resolver_eval) ===")
    for r in (trd.get("top_priority_denied_by_reason") or [])[:12]:
        print(f"  {r.get('reason')}: {r.get('count')}")

    print("\n=== strategy × resolved_tier (resolver, top {}) ===".format(max_cross))
    for r in (trd.get("cross_tab_strategy_x_resolved_tier") or [])[:max_cross]:
        print(f"  {r.get('strategy')} / {r.get('resolved_tier')}: {r.get('count')}")

    print("\n=== score_distribution (effective_signal_score @ resolver) ===")
    for r in (trd.get("score_distribution") or []):
        b = r.get("bucket")
        c = r.get("count")
        if int(c or 0) > 0:
            print(f"  {b}: {c}")

    print("\n=== funnels (resolver) ===")
    tf = trd.get("top_priority_eligibility_funnel") or {}
    sf = trd.get("strong_eligibility_funnel") or {}
    print("  top_priority:", json.dumps(tf, ensure_ascii=False))
    print("  strong:", json.dumps(sf, ensure_ascii=False))

    soft = ar.get("soft_pass_eval") or {}
    cd = ar.get("cooldown_bypass_eval") or {}
    print("\n=== execution_policy soft / cooldown (cùng cửa sổ) ===")
    print(f"  soft_pass_attempted_n: {int(soft.get('attempted_n') or 0)}")
    print(f"  soft_pass_applied_n: {int(soft.get('applied_n') or 0)}")
    print(f"  cooldown_bypass_eval attempted_n: {int(cd.get('attempted_n') or 0)}")
    print(f"  cooldown_bypass_eval applied_n: {int(cd.get('applied_n') or 0)}")

    note = trd.get("note_apply_opportunity_ranking")
    if note:
        print("\n=== note ===")
        print(f"  {note}")


def main() -> int:
    p = argparse.ArgumentParser(description="Tier resolver diagnostics từ decision_log (read-only).")
    p.add_argument("--hours", type=float, default=24.0, help="Cửa sổ lookback (default 24h).")
    p.add_argument(
        "--decision-log",
        type=Path,
        default=None,
        help="Đường dẫn decision_log.jsonl (mặc định data/decision_log.jsonl).",
    )
    p.add_argument("--json", action="store_true", help="In JSON: tier_resolver_diagnostics + tier_resolved slice.")
    p.add_argument(
        "--max-cross",
        type=int,
        default=15,
        help="Số dòng tối đa cho strategy×resolved_tier trong bản tóm tắt.",
    )
    args = p.parse_args()

    rep = build_execution_funnel_report(
        decision_log_path=args.decision_log,
        window_hours=float(args.hours),
    )
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if args.json:
        ar = rep.get("execution_policy_activation_rollups") or {}
        out = {
            "window_hours": rep.get("window_hours"),
            "generated_at_unix": rep.get("generated_at_unix"),
            "execution_policy_enabled": rep.get("execution_policy_enabled"),
            "tier_resolved_counts": ar.get("tier_resolved_counts"),
            "tier_resolved_counts_scalar": ar.get("tier_resolved_counts_scalar"),
            "tier_resolver_diagnostics": ar.get("tier_resolver_diagnostics"),
            "soft_pass_eval": ar.get("soft_pass_eval"),
            "cooldown_bypass_eval": ar.get("cooldown_bypass_eval"),
            "execution_policy_resolved_config": rep.get("execution_policy_resolved_config"),
            "system_alerts": rep.get("system_alerts"),
        }
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
        return 0

    _print_summary(rep, max_cross=max(1, int(args.max_cross)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
