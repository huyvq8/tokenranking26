"""
Side bias audit: decision_log.jsonl + optional DB + optional trading_lab.log.

Reads pipeline events (cycle summaries, entry_opened / entry_rejected, diagnostics)
and outputs JSON + human-readable text. Documents methodology and known log gaps.

  python scripts/report_side_bias_audit.py [--log PATH] [--hours-24 24] [--hours-7d 168] [--db] [--app-log PATH]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

_ROOT = root
_DEFAULT_LOG = _ROOT / "data" / "decision_log.jsonl"
_DEFAULT_APP_LOG = _ROOT / "logs" / "trading_lab.log"

# Reason codes emitted *before* signals_fired.append on the main execution path (cycle.py ~1919).
# Used to bucket "raw candidate" rejects that carry native_signal / side.
_PRE_SIGNALS_FIRED_REASON_CODES = frozenset(
    {
        "BOT_EDGE_MIN_SCORE",
        "STOP_DISTANCE_TOO_TIGHT",
        "MR_NO_REVERSAL_CONFIRMATION",
        "CANDIDATE_LOW_PLANNED_R",
        "PENALTY_TIER_REJECT",
        "EXPLORATION_QUOTA_FULL",
        # Exploration quota uses dynamic code; normalize below.
    }
)

# Rejects that only happen after a signal passed risk and sizing gates (post–signals_fired list append).
# Volatility hard-block after append is NOT logged to decision_log (see cycle.py) — noted in output.
_POST_SIGNALS_FIRED_LIKELY_CODES = frozenset(
    {
        "PRE_SIZING_BELOW_MIN_EXECUTABLE",
        "VOLATILITY_REDUCED_TOO_SMALL",
        "PRE_BRAIN_TRADABILITY_GUARD",
        "NOTIONAL_CAPPED_BY_POLICY",
        "ENTRY_COOLDOWN",
        "ADAPTIVE_REENTRY_STRICT_FAIL",
    }
)

_STRAT_FAMILIES = (
    "trend_following",
    "breakout_momentum",
    "mean_reversion",
    "liquidity_sweep_reversal",
)


def _parse_ts(row: dict[str, Any]) -> datetime | None:
    ts = row.get("ts")
    if not isinstance(ts, str) or not ts.strip():
        return None
    try:
        d = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        return None


def _norm_side(v: Any) -> str:
    s = str(v or "").strip().lower()
    if s in ("long", "short"):
        return s
    return "unknown"


def _payload(row: dict[str, Any]) -> dict[str, Any]:
    pl = row.get("payload")
    return pl if isinstance(pl, dict) else {}


def _extract_side(row: dict[str, Any]) -> str:
    pl = _payload(row)
    ns = pl.get("native_signal")
    if isinstance(ns, dict) and ns.get("side") is not None:
        return _norm_side(ns.get("side"))
    if pl.get("side") is not None:
        return _norm_side(pl.get("side"))
    return "unknown"


def _infer_side_entry_opened(row: dict[str, Any]) -> str:
    """payload often omits side; use native_signal then strategy heuristics (see implementations.py)."""
    s = _extract_side(row)
    if s != "unknown":
        return s
    strat = _norm_strategy(row.get("strategy_name"))
    if strat == "liquidity_sweep_reversal" or strat.startswith("short_"):
        return "short"
    if strat in _STRAT_FAMILIES:
        return "long"
    return "unknown"


def _norm_strategy(name: str | None) -> str:
    s = (name or "").strip()
    return s or "unknown"


def _exploration_quota_norm(rc: str) -> str:
    if rc.startswith("EXPLORATION_QUOTA"):
        return "EXPLORATION_QUOTA_FULL"
    return rc


def _is_pre_signal_reason(rc: str) -> bool:
    r = (rc or "").strip()
    if not r:
        return False
    if _exploration_quota_norm(r) == "EXPLORATION_QUOTA_FULL":
        return True
    return r in _PRE_SIGNALS_FIRED_REASON_CODES


def _is_post_signal_reason(rc: str) -> bool:
    r = (rc or "").strip()
    if r in _POST_SIGNALS_FIRED_LIKELY_CODES:
        return True
    if r.startswith("RISK_") or r.startswith("MAX_") or r.startswith("PORTFOLIO_"):
        return True
    if r.startswith("ENTRY_") and r not in ("ENTRY_OPENED",):
        return True
    if r.startswith("CONTEXT_GATE_") or r.startswith("GATE_"):
        return True
    return False


def _iter_jsonl(path: Path) -> Any:
    if not path.exists():
        return
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _aggregate_cycle_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    raw_sum = 0
    sig_sum = 0
    opened_sum = 0
    n = 0
    for r in rows:
        if str(r.get("event") or "") != "cycle_execution_summary":
            continue
        pl = _payload(r)
        raw_sum += int(pl.get("raw_candidates_count") or 0)
        sig_sum += int(pl.get("signals_fired_count") or 0)
        opened_sum += int(pl.get("opened_count") or 0)
        n += 1
    return {
        "cycle_execution_summary_rows": n,
        "sum_raw_candidates_count": raw_sum,
        "sum_signals_fired_count": sig_sum,
        "sum_opened_count": opened_sum,
    }


def _count_side_strat(cnt: Counter[tuple[str, str]]) -> dict[str, Any]:
    by_side = {"long": 0, "short": 0, "unknown": 0}
    by_strategy: dict[str, dict[str, int]] = defaultdict(lambda: {"long": 0, "short": 0, "unknown": 0})
    for (side, strat), n in cnt.items():
        by_side[side] = by_side.get(side, 0) + n
        by_strategy[strat][side] = by_strategy[strat].get(side, 0) + n
    return {"all": by_side, "by_strategy": dict(by_strategy)}


def _db_open_trades_by_side(
    *,
    cut: datetime,
) -> dict[str, Any] | None:
    try:
        from sqlalchemy import select

        from core.db import SessionLocal
        from core.portfolio.models import Trade
    except Exception as e:
        return {"error": str(e), "available": False}

    try:
        with SessionLocal() as db:
            q = select(Trade).where(
                Trade.action == "open",
                Trade.created_at >= cut.replace(tzinfo=None),
            )
            rows = list(db.scalars(q))
    except Exception as e:
        return {"error": str(e), "available": False}

    c_side = Counter()
    c_pair: Counter[tuple[str, str]] = Counter()
    for t in rows:
        sd = _norm_side(getattr(t, "side", None))
        st = _norm_strategy(getattr(t, "strategy_name", None))
        c_side[sd] += 1
        c_pair[(sd, st)] += 1
    return {
        "available": True,
        "open_trade_rows": len(rows),
        "by_side": dict(c_side),
        "by_strategy_side": _count_side_strat(c_pair),
    }


def _scan_app_log_short_blocks(path: Path, *, cut: datetime) -> dict[str, Any]:
    if not path.exists():
        return {"available": False, "note": f"missing file: {path}"}
    pat = re.compile(
        r"STRATEGY_BLOCKED_BY_PROFILE symbol=(\S+) short=disabled \(token_type=(\S+)\)",
    )
    by_symbol: Counter[str] = Counter()
    by_token_type: Counter[str] = Counter()
    n = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                # crude ts parse: assume ISO-like prefix optional
                m = pat.search(line)
                if not m:
                    continue
                sym, tt = m.group(1), m.group(2)
                by_symbol[sym] += 1
                by_token_type[tt] += 1
                n += 1
    except Exception as e:
        return {"available": False, "error": str(e)}
    return {
        "available": True,
        "lines_matched": n,
        "by_symbol": dict(by_symbol),
        "by_token_type": dict(by_token_type),
        "note": "Timestamps not filtered (log line format varies); full-file scan.",
    }


def _build_window_report(
    rows: list[dict[str, Any]],
    *,
    window_hours: float,
    window_label: str,
) -> dict[str, Any]:
    cycle = _aggregate_cycle_summary(rows)

    # entry_opened
    eo_ct: Counter[tuple[str, str]] = Counter()
    for r in rows:
        if str(r.get("event") or "") != "entry_opened":
            continue
        side = _infer_side_entry_opened(r)
        strat = _norm_strategy(r.get("strategy_name"))
        eo_ct[(side, strat)] += 1

    # entry_rejected
    er_ct: Counter[tuple[str, str]] = Counter()
    er_reason_by_side: dict[str, Counter[str]] = {
        "long": Counter(),
        "short": Counter(),
        "unknown": Counter(),
    }
    pre_sig_ct: Counter[tuple[str, str]] = Counter()
    post_sig_ct: Counter[tuple[str, str]] = Counter()

    exec_pol_short_skip = 0
    exec_pol_by_sym: Counter[str] = Counter()

    advisory_ct: Counter[tuple[str, str]] = Counter()

    for r in rows:
        ev = str(r.get("event") or "")
        rc = str(r.get("reason_code") or "").strip()
        rc = _exploration_quota_norm(rc)

        if ev == "execution_policy_activation":
            pl = _payload(r)
            if str(pl.get("skip_reason") or "") == "short_side_skipped":
                exec_pol_short_skip += 1
                sym = str(r.get("symbol") or pl.get("symbol") or "").strip().upper()
                if sym:
                    exec_pol_by_sym[sym] += 1
            continue

        if ev == "strategy_advisory_candidate":
            side = _extract_side(r)
            advisory_ct[(side, _norm_strategy(r.get("strategy_name")))] += 1
            continue

        if ev != "entry_rejected":
            continue

        side = _extract_side(r)
        strat = _norm_strategy(r.get("strategy_name"))
        er_ct[(side, strat)] += 1
        er_reason_by_side[side][rc] += 1

        if _is_pre_signal_reason(rc):
            pre_sig_ct[(side, strat)] += 1
        if _is_post_signal_reason(rc) or rc.startswith("ENTRY_TIMING") or rc.startswith("EXECUTION_POLICY"):
            post_sig_ct[(side, strat)] += 1

    def _top_reasons(side: str, n: int = 12) -> dict[str, int]:
        return dict(er_reason_by_side.get(side, Counter()).most_common(n))

    er_long = sum(c for (s, _), c in er_ct.items() if s == "long")
    er_short = sum(c for (s, _), c in er_ct.items() if s == "short")
    er_unk = sum(c for (s, _), c in er_ct.items() if s == "unknown")

    eo_long = sum(c for (s, _), c in eo_ct.items() if s == "long")
    eo_short = sum(c for (s, _), c in eo_ct.items() if s == "short")

    pre_total = sum(pre_sig_ct.values())
    post_total = sum(post_sig_ct.values())

    return {
        "window_hours": window_hours,
        "label": window_label,
        "cycle_execution_summary_rollup": cycle,
        "raw_candidates": {
            "note": (
                "Per-side raw counts are not stored on cycle_execution_summary. "
                "Logged proxy = entry_rejected with pre-signals_fired reason codes (see methodology)."
            ),
            "logged_pre_signal_proxy": _count_side_strat(pre_sig_ct),
            "logged_pre_signal_event_count": pre_total,
            "cycle_total_raw_candidates_no_side": cycle["sum_raw_candidates_count"],
        },
        "signals_fired": {
            "note": (
                "cycle_execution_summary stores counts + symbols only (no side). "
                "Proxy = entry_rejected with post–signals_fired-like reason codes + entry_opened (see methodology)."
            ),
            "cycle_total_signals_fired_no_side": cycle["sum_signals_fired_count"],
            "logged_post_signal_proxy": _count_side_strat(post_sig_ct),
            "logged_post_signal_event_count": post_total,
            "entry_opened_proxy": _count_side_strat(eo_ct),
            "entry_opened_event_count": eo_long + eo_short + sum(
                c for (s, _), c in eo_ct.items() if s == "unknown"
            ),
        },
        "entry_opened": {
            "all": {
                "long": eo_long,
                "short": eo_short,
                "unknown": sum(c for (s, _), c in eo_ct.items() if s == "unknown"),
            },
            "by_strategy": _count_side_strat(eo_ct)["by_strategy"],
            "long_share_pct": round(100.0 * eo_long / max(1, eo_long + eo_short), 2),
        },
        "entry_rejected": {
            "all": {"long": er_long, "short": er_short, "unknown": er_unk},
            "by_strategy": _count_side_strat(er_ct)["by_strategy"],
            "top_reasons_by_side": {
                "long": _top_reasons("long"),
                "short": _top_reasons("short"),
                "unknown": _top_reasons("unknown"),
            },
        },
        "execution_policy_short_skips": {
            "count": exec_pol_short_skip,
            "by_symbol_top": dict(exec_pol_by_sym.most_common(20)),
            "note": "From execution_policy_activation when skip_reason=short_side_skipped (entry_timing path).",
        },
        "strategy_advisory_candidates": {
            "counts": _count_side_strat(advisory_ct),
            "note": "Advisory-only strategies (non-exec scope); not raw execution candidates.",
        },
    }


def _diagnosis(rep_24: dict[str, Any], rep_7: dict[str, Any], code_notes: list[str]) -> dict[str, Any]:
    eo = rep_24.get("entry_opened") or {}
    long_share = float(eo.get("long_share_pct") or 0)
    pre = (
        (rep_24.get("raw_candidates") or {}).get("logged_pre_signal_proxy") or {}
    ).get("all") or {}
    short_pre = int(pre.get("short") or 0)
    long_pre = int(pre.get("long") or 0)

    reasons = []
    bias_starts = "mixed"

    if long_share >= 90:
        reasons.append("entry_opened long_share >= 90% in 24h window — strong live bias.")
    if short_pre + long_pre > 0 and short_pre / max(1, short_pre + long_pre) < 0.05:
        reasons.append("pre-signal logged rejects are overwhelmingly long-labeled (strategy.evaluate outputs).")

    if any("only return StrategySignal with side 'long'" in x for x in code_notes):
        reasons.append("Strategy implementations: three core strategies are long-only; only liquidity_sweep_reversal emits short in evaluate().")
    if any("meme token_type sets shortability=disabled" in x for x in code_notes):
        reasons.append("Token routing: meme profile disables shorts entirely at Smart Short Engine gate.")

    if any("entry_timing.py" in x and "long" in x for x in code_notes):
        reasons.append("Entry timing: non-long side returns early (short_side_skipped in diagnostics when enabled).")

    if long_share >= 85 and short_pre < 5:
        bias_starts = "strategy_generation"
    elif rep_24.get("execution_policy_short_skips", {}).get("count", 0) > 50:
        bias_starts = "signal_filter"

    return {
        "bias_starts_at": bias_starts,
        "main_reasons": reasons,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Side bias audit report (decision_log + DB + optional app log).")
    ap.add_argument("--log", type=Path, default=None, help="decision_log.jsonl path")
    ap.add_argument("--hours-24", type=float, default=24.0, dest="hours_24")
    ap.add_argument("--hours-7d", type=float, default=168.0, dest="hours_7d")
    ap.add_argument("--db", action="store_true", help="Include DB open trades breakdown")
    ap.add_argument("--app-log", type=Path, default=None, help="trading_lab.log for STRATEGY_BLOCKED_BY_PROFILE lines")
    ap.add_argument("--json-out", type=Path, default=None, help="Write full JSON report to file")
    args = ap.parse_args()

    log_path = args.log or _DEFAULT_LOG
    now = datetime.now(timezone.utc)
    cut_24 = now - timedelta(hours=float(args.hours_24))
    cut_7 = now - timedelta(hours=float(args.hours_7d))

    # Read full JSONL (streaming); two passes would be expensive — single pass, filter into two windows.
    rows_7: list[dict[str, Any]] = []
    for row in _iter_jsonl(log_path):
        dt = _parse_ts(row)
        if dt is None:
            continue
        if dt >= cut_7:
            rows_7.append(row)

    rows_24: list[dict[str, Any]] = []
    for r in rows_7:
        dt = _parse_ts(r)
        if dt is not None and dt >= cut_24:
            rows_24.append(r)

    rep_24 = _build_window_report(rows_24, window_hours=float(args.hours_24), window_label="24h")
    rep_7 = _build_window_report(rows_7, window_hours=float(args.hours_7d), window_label="7d")

    code_audit_findings = [
        "core/strategies/implementations.py: TrendFollowingStrategy, BreakoutMomentumStrategy, MeanReversionStrategy only return StrategySignal with side 'long'.",
        "core/strategies/implementations.py: LiquiditySweepReversalStrategy returns side 'short' (and narrow regime/change_24h gate).",
        "core/orchestration/cycle.py: Smart Short Engine runs after primary strategies; skipped when profile.shortability == 'disabled' (e.g. meme).",
        "core/intelligence/strategy_policy_registry.py: meme token_type sets shortability=disabled; major/low_cap use restricted.",
        "core/signals/entry_timing.py: if side.lower() != 'long', confirmation path is skipped (diagnostics may emit short_side_skipped).",
        "core/orchestration/cycle.py: VOLATILITY_GUARD_BLOCK after signals_fired.append does not call log_decision - under-reported in entry_rejected.",
    ]

    db_part: dict[str, Any] | None = None
    if args.db:
        db_part = {
            "since_24h": _db_open_trades_by_side(cut=cut_24),
            "since_7d": _db_open_trades_by_side(cut=cut_7),
        }

    app_log_path = args.app_log if args.app_log is not None else _DEFAULT_APP_LOG
    token_blocks = _scan_app_log_short_blocks(app_log_path, cut=cut_24)

    # Strategy-only long dominance (from logged pre-signal proxy, 7d)
    strat_short: dict[str, int] = {}
    strat_long: dict[str, int] = {}
    pre7 = (rep_7.get("raw_candidates") or {}).get("logged_pre_signal_proxy") or {}
    bs = pre7.get("by_strategy") or {}
    for strat, sides in bs.items():
        strat_long[strat] = int((sides or {}).get("long") or 0)
        strat_short[strat] = int((sides or {}).get("short") or 0)

    strategy_long_only_heuristic = {
        s: {
            "long": strat_long.get(s, 0),
            "short": strat_short.get(s, 0),
            "mostly_long_only_logged": bool(
                strat_short.get(s, 0) == 0 and strat_long.get(s, 0) > 20
            ),
        }
        for s in _STRAT_FAMILIES
    }

    diagnosis_block = _diagnosis(rep_24, rep_7, code_audit_findings)
    out: dict[str, Any] = {
        "generated_at_utc": now.isoformat(),
        "decision_log_path": str(log_path.resolve()),
        "windows": {"24h": rep_24, "7d": rep_7},
        "db": db_part,
        "token_profile_short_blocks_from_app_log": token_blocks,
        "strategy_pre_signal_proxy": strategy_long_only_heuristic,
        "code_audit_findings": code_audit_findings,
        "methodology": {
            "raw_candidates_side": (
                "True per-side raw candidate totals exist only as cycle-level counts without side. "
                "We count entry_rejected rows whose reason_code is classified as pre–signals_fired (see _PRE_SIGNALS_FIRED_REASON_CODES) "
                "and extract side from payload.native_signal.side or payload.side."
            ),
            "signals_fired_side": (
                "cycle_execution_summary logs signals_fired_count and symbols, not side. "
                "We approximate using post–signals_fired-like entry_rejected reasons plus entry_opened distribution."
            ),
            "known_gaps": [
                "Silent continues (e.g. 4h trend filter, edge pipeline failures without log_decision) do not appear in JSONL.",
                "VOLATILITY_GUARD_BLOCK path does not emit entry_rejected.",
                "entry_reject dedupe may suppress repeated rejects — undercount vs true attempts.",
            ],
        },
        "diagnosis": diagnosis_block,
        "report": _canonical_report_schema(
            rep_24,
            rep_7,
            diagnosis_block,
            token_blocks,
            strategy_long_only_heuristic,
        ),
    }

    text = _pretty_text(out)
    print(text)
    if args.json_out:
        args.json_out.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[JSON written to {args.json_out}]")


def _pretty_text(out: dict[str, Any]) -> str:
    lines = []
    lines.append("=== Side bias audit ===")
    lines.append(f"decision_log: {out.get('decision_log_path')}")
    w = out.get("windows") or {}
    for label in ("24h", "7d"):
        ww = w.get(label) or {}
        lines.append(f"\n--- Window {label} ({ww.get('window_hours')}h) ---")
        cy = (ww.get("cycle_execution_summary_rollup") or {})
        lines.append(
            f"Cycle rollups: raw_candidates={cy.get('sum_raw_candidates_count')} "
            f"signals_fired={cy.get('sum_signals_fired_count')} opened={cy.get('sum_opened_count')} "
            f"(N cycles={cy.get('cycle_execution_summary_rows')})"
        )
        eo = ww.get("entry_opened") or {}
        lines.append(
            f"entry_opened: long={eo.get('all', {}).get('long')} short={eo.get('all', {}).get('short')} "
            f"long_share%={eo.get('long_share_pct')}"
        )
        er = ww.get("entry_rejected") or {}
        lines.append(
            f"entry_rejected events: long={er.get('all', {}).get('long')} short={er.get('all', {}).get('short')}"
        )
        pol = ww.get("execution_policy_short_skips") or {}
        lines.append(f"execution_policy short_side_skipped: {pol.get('count')}")
    lines.append("\n--- Diagnosis ---")
    d = out.get("diagnosis") or {}
    lines.append(f"bias_starts_at: {d.get('bias_starts_at')}")
    for m in d.get("main_reasons") or []:
        lines.append(f"  - {m}")
    lines.append("\n--- Code audit (static) ---")
    for c in out.get("code_audit_findings") or []:
        lines.append(f"  - {c}")
    db = out.get("db")
    if isinstance(db, dict) and db:
        lines.append("\n--- DB (trades action=open) ---")
        for k, v in db.items():
            if isinstance(v, dict) and v.get("available"):
                lines.append(f"  {k}: by_side={v.get('by_side')} n={v.get('open_trade_rows')}")
    return "\n".join(lines)


def _canonical_report_schema(
    rep_24: dict[str, Any],
    rep_7: dict[str, Any],
    diagnosis: dict[str, Any],
    token_blocks: dict[str, Any],
    strategy_proxy: dict[str, Any],
) -> dict[str, Any]:
    """Shape aligned with audit request (methodology notes embedded per window)."""

    def _win(w: dict[str, Any], hours: float) -> dict[str, Any]:
        rc = w.get("raw_candidates") or {}
        sg = w.get("signals_fired") or {}
        eo = w.get("entry_opened") or {}
        er = w.get("entry_rejected") or {}
        tr = er.get("top_reasons_by_side") or {}
        return {
            "window_hours": hours,
            "raw_candidates": {
                "all": (rc.get("logged_pre_signal_proxy") or {}).get("all")
                or {"long": 0, "short": 0},
                "by_strategy": (rc.get("logged_pre_signal_proxy") or {}).get("by_strategy")
                or {},
                "cycle_total_no_side_breakdown": rc.get("cycle_total_raw_candidates_no_side"),
                "note": rc.get("note"),
            },
            "signals_fired": {
                "all": (sg.get("logged_post_signal_proxy") or {}).get("all")
                or {"long": 0, "short": 0},
                "by_strategy": (sg.get("logged_post_signal_proxy") or {}).get("by_strategy")
                or {},
                "cycle_total_no_side_breakdown": sg.get("cycle_total_signals_fired_no_side"),
                "entry_opened_side_breakdown": (sg.get("entry_opened_proxy") or {}).get("all"),
                "note": sg.get("note"),
            },
            "entry_opened": {
                "all": eo.get("all") or {},
                "by_strategy": eo.get("by_strategy") or {},
                "long_share_pct": eo.get("long_share_pct"),
            },
            "entry_rejected": {
                "all": er.get("all") or {},
                "by_strategy": er.get("by_strategy") or {},
                "top_reasons_by_side": {
                    "long": tr.get("long") or {},
                    "short": tr.get("short") or {},
                },
            },
        }

    tb = token_blocks or {}
    return {
        "24h": _win(rep_24, float(rep_24.get("window_hours") or 24)),
        "7d": _win(rep_7, float(rep_7.get("window_hours") or 168)),
        "diagnosis": diagnosis,
        "token_profile_short_blocks": {
            "count": int(tb.get("lines_matched") or 0),
            "by_symbol": tb.get("by_symbol") or {},
            "by_token_type": tb.get("by_token_type") or {},
            "source": tb.get("note") or "",
        },
        "strategy_long_short_proxy_7d": strategy_proxy,
    }


if __name__ == "__main__":
    main()
