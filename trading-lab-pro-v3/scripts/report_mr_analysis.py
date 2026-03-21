#!/usr/bin/env python3
"""CLI: MR reject summary + optional forward replay (Binance klines)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from core.market_data.client import get_klines_1h
from core.observability.mr_entry_analytics import (
    forward_replay_summary,
    iter_mr_reject_rows,
    near_miss_table,
    summarize_mr_rejects,
)
from core.observability.mr_decision_scorecard import build_mr_decision_scorecard
from core.risk.mr_experiment_governance import build_mr_experiment_governance


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json-out", type=str, default="", help="Write combined JSON report")
    ap.add_argument("--replay", action="store_true", help="Fetch klines for forward replay (rate limited)")
    ap.add_argument("--replay-max", type=int, default=25)
    ap.add_argument("--scorecard", action="store_true", help="Full decision scorecard (more API calls)")
    ap.add_argument("--scorecard-max", type=int, default=80)
    ap.add_argument(
        "--ev",
        action="store_true",
        help="Include MR EV summary (runs scorecard replay if --scorecard not set)",
    )
    ap.add_argument(
        "--ev-include-timeout-mark",
        action="store_true",
        help="Strict EV: include neither/timeout rows using mark-to-close R",
    )
    ap.add_argument(
        "--capital-impact",
        action="store_true",
        help="Include capital impact summary (runs scorecard replay if --scorecard not set)",
    )
    args = ap.parse_args()

    rows = iter_mr_reject_rows()
    summ = summarize_mr_rejects(rows)
    near = near_miss_table(rows, max_rows=300)
    rep: dict = {"summary": summ, "near_miss": near}
    need_scorecard = bool(args.scorecard or args.ev or args.capital_impact)
    if need_scorecard:
        sc = build_mr_decision_scorecard(
            rows,
            fetch_klines=lambda sym, lim: get_klines_1h(sym, limit=lim),
            max_replays=args.scorecard_max,
            ev_include_timeout_mark_to_market=bool(args.ev_include_timeout_mark),
        )
        rep["decision_scorecard"] = sc
        if args.ev:
            rep["mr_ev_summary"] = sc.get("ev_summary")
        if args.capital_impact:
            rep["mr_capital_impact_summary"] = sc.get("capital_impact_summary")
        rep["experiment_governance"] = build_mr_experiment_governance(
            scorecard=sc,
            is_live_binance_execution=False,
        )
    if args.replay:
        rep["forward_replay"] = forward_replay_summary(
            rows,
            fetch_klines=lambda sym, lim: get_klines_1h(sym, limit=lim),
            max_replays=args.replay_max,
        )
    print(json.dumps(summ, indent=2))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(rep, indent=2), encoding="utf-8")
        print(f"Wrote {args.json_out}")


if __name__ == "__main__":
    main()
