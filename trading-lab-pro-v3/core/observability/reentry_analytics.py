"""
Re-entry analytics from decision_log.jsonl (Adaptive Re-entry Gate v1).
Spec: docs/v9/reentry_analytics_dashboard_v_1.md
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

_ROOT = Path(__file__).resolve().parent.parent.parent
_LOG_PATH = _ROOT / "data" / "decision_log.jsonl"

REJECT_CODES_REENTRY = frozenset({"ENTRY_COOLDOWN", "ADAPTIVE_REENTRY_STRICT_FAIL"})

# Canonical strategy_name → short label for dashboards / reports
REENTRY_STRATEGY_FAMILIES: tuple[tuple[str, str], ...] = (
    ("mean_reversion", "MR"),
    ("trend_following", "trend"),
    ("breakout_momentum", "breakout"),
    ("liquidity_sweep_reversal", "sweep"),
)

# Heuristic thresholds — tune via config later if needed
DEFAULT_ASSESSMENT_THRESHOLDS: dict[str, Any] = {
    "min_reentry_events": 14,
    "min_replay_sample": 8,
    "min_strict_closed": 5,
    "missed_strict_too_high": 0.42,
    "missed_moderate": 0.32,
    "revenge_strict_too_low": 0.28,
    "revenge_healthy_min": 0.32,
    "strict_win_rate_loose": 0.38,
    "strict_win_rate_ok": 0.45,
}


def strategy_family_label(strategy_name: str | None) -> str | None:
    s = (strategy_name or "").strip()
    for key, lab in REENTRY_STRATEGY_FAMILIES:
        if s == key:
            return lab
    return None


def is_reentry_family_strategy(strategy_name: str | None) -> bool:
    return strategy_family_label(strategy_name) is not None


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        return None


def load_decision_log_rows(log_path: Path | None = None) -> list[dict[str, Any]]:
    p = log_path or _LOG_PATH
    if not p.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        raw = p.read_text(encoding="utf-8")
    except Exception:
        return []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def _payload(row: dict) -> dict[str, Any]:
    pl = row.get("payload")
    return pl if isinstance(pl, dict) else {}


def row_has_reentry_fields(row: dict) -> bool:
    pl = _payload(row)
    if pl.get("reentry_override_applied"):
        return True
    if pl.get("reentry_decision") is not None:
        return True
    if pl.get("reentry_strict_bypass"):
        return True
    return False


def effective_decision_label(pl: dict) -> str | None:
    if pl.get("reentry_strict_bypass"):
        return "allow_strict"
    d = pl.get("reentry_decision")
    if d is None or d == "":
        return None
    return str(d).strip().lower() or None


def filter_rows_by_window(rows: list[dict], *, hours: float, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    cut = now - timedelta(hours=float(hours))
    out: list[dict] = []
    for r in rows:
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None or dt < cut:
            continue
        out.append(r)
    return out


def aggregate_reentry_metrics(
    rows: list[dict],
    *,
    hours: float,
    now: datetime | None = None,
    top_symbols: int = 12,
    strategy_name: str | None = None,
) -> dict[str, Any]:
    """
    Aggregates over [now-hours, now]. Uses rows pre-filtered or full log (filtered inside).
    If strategy_name is set, only rows for that strategy_name are included.
    """
    now = now or datetime.now(timezone.utc)
    window_rows = filter_rows_by_window(rows, hours=hours, now=now)
    if strategy_name:
        sn = (strategy_name or "").strip()
        window_rows = [r for r in window_rows if str(r.get("strategy_name") or "").strip() == sn]
    decision_dist: dict[str, int] = defaultdict(int)
    by_strategy: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    sym_counts: dict[str, int] = defaultdict(int)
    exit_reason_counts: dict[str, int] = defaultdict(int)
    base_secs: list[float] = []
    eff_secs: list[float] = []

    for r in window_rows:
        ev = str(r.get("event") or "")
        pl = _payload(r)
        if not row_has_reentry_fields(r):
            continue
        dec = effective_decision_label(pl)
        if dec:
            decision_dist[dec] += 1
        strat = str(r.get("strategy_name") or "").strip() or "unknown"
        if dec:
            by_strategy[strat][dec] += 1
        sym = str(r.get("symbol") or "").strip().upper()
        if sym:
            sym_counts[sym] += 1
        prev_ex = pl.get("previous_trade_exit_reason")
        if prev_ex:
            exit_reason_counts[str(prev_ex).strip().lower()] += 1
        if pl.get("cooldown_base_seconds") is not None:
            try:
                base_secs.append(float(pl["cooldown_base_seconds"]))
            except (TypeError, ValueError):
                pass
        if pl.get("cooldown_effective_seconds") is not None:
            try:
                eff_secs.append(float(pl["cooldown_effective_seconds"]))
            except (TypeError, ValueError):
                pass

    avg_base = round(sum(base_secs) / len(base_secs), 2) if base_secs else None
    avg_eff = round(sum(eff_secs) / len(eff_secs), 2) if eff_secs else None
    ratio = None
    if avg_base and avg_base > 0 and avg_eff is not None:
        ratio = round(1.0 - (avg_eff / avg_base), 4)

    top_sym = sorted(sym_counts.items(), key=lambda x: -x[1])[: int(top_symbols)]

    return {
        "window_hours": float(hours),
        "rows_in_window_total": len(window_rows),
        "reentry_annotated_events": sum(1 for r in window_rows if row_has_reentry_fields(r)),
        "decision_distribution": dict(decision_dist),
        "by_strategy": {k: dict(v) for k, v in by_strategy.items()},
        "top_symbols": [{"symbol": s, "count": n} for s, n in top_sym],
        "by_previous_exit_reason": dict(exit_reason_counts),
        "cooldown_stats": {
            "avg_base_cooldown": avg_base,
            "avg_effective_cooldown": avg_eff,
            "cooldown_reduction_ratio": ratio,
            "sample_size_base": len(base_secs),
            "sample_size_effective": len(eff_secs),
        },
    }


def iter_reentry_block_reject_rows(
    rows: list[dict],
    *,
    hours: float,
    now: datetime | None = None,
    strategy_name: str | None = None,
) -> list[dict]:
    """entry_rejected + cooldown codes + gate said block + prices for replay."""
    now = now or datetime.now(timezone.utc)
    cut = now - timedelta(hours=float(hours))
    sn_f = (strategy_name or "").strip() or None
    out: list[dict] = []
    for r in rows:
        if str(r.get("event") or "") != "entry_rejected":
            continue
        if str(r.get("reason_code") or "") not in REJECT_CODES_REENTRY:
            continue
        pl = _payload(r)
        if str(pl.get("reentry_decision") or "").lower() != "block":
            continue
        if sn_f and str(r.get("strategy_name") or "").strip() != sn_f:
            continue
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None or dt < cut:
            continue
        out.append(r)
    return out


def _reject_ts_ms_from_row(row: dict) -> int | None:
    ts = row.get("ts")
    if not ts or not isinstance(ts, str):
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return int(d.timestamp() * 1000)
    except Exception:
        return None


def replay_reentry_block_row(
    row: dict,
    *,
    fetch_klines: Callable[[str, int], list],
    kline_limit: int = 120,
) -> dict[str, Any]:
    from core.observability.mr_forward_replay import classify_forward_path_long_detail

    pl = _payload(row)
    sym = (row.get("symbol") or "").strip().upper()
    if not sym:
        return {"skipped": True, "reason": "no_symbol"}
    entry = pl.get("entry_price")
    sl = pl.get("stop_loss")
    tp = pl.get("take_profit")
    try:
        entry_f = float(entry) if entry is not None else 0.0
        sl_f = float(sl) if sl is not None else None
        tp_f = float(tp) if tp is not None else None
    except (TypeError, ValueError):
        return {"skipped": True, "reason": "bad_prices"}
    if entry_f <= 0 or sl_f is None or tp_f is None:
        return {"skipped": True, "reason": "missing_levels"}
    native = pl.get("native_signal") if isinstance(pl.get("native_signal"), dict) else {}
    side = str(native.get("side") or "long").lower()
    if side != "long":
        return {"skipped": True, "reason": "non_long_replay_v1"}
    rts = _reject_ts_ms_from_row(row)
    if rts is None:
        return {"skipped": True, "reason": "no_ts"}
    try:
        klines = fetch_klines(sym, kline_limit)
    except Exception as e:
        return {"skipped": True, "reason": f"klines:{e}"}
    pr_raw = pl.get("planned_r_multiple")
    try:
        pr_f = float(pr_raw) if pr_raw is not None else None
    except (TypeError, ValueError):
        pr_f = None
    det = classify_forward_path_long_detail(
        klines,
        reject_ts_ms=rts,
        entry=entry_f,
        stop=sl_f,
        take_profit=tp_f,
        planned_r_multiple=pr_f,
    )
    return {
        "symbol": sym,
        "forward_outcome": det.get("outcome"),
        "max_favorable_excursion_r": det.get("max_favorable_excursion_r"),
        "max_adverse_excursion_r": det.get("max_adverse_excursion_r"),
        "bars_to_outcome": det.get("bars_to_outcome"),
    }


def forward_rates_from_block_replays(
    rows: list[dict],
    *,
    fetch_klines: Callable[[str, int], list],
    max_replays: int = 60,
) -> dict[str, Any]:
    missed = 0
    revenge = 0
    inconclusive = 0
    n = 0
    for r in reversed(rows):
        if n >= max_replays:
            break
        rep = replay_reentry_block_row(r, fetch_klines=fetch_klines)
        if rep.get("skipped"):
            continue
        n += 1
        oc = str(rep.get("forward_outcome") or "")
        mfe = rep.get("max_favorable_excursion_r")
        try:
            mfe_f = float(mfe) if mfe is not None else 0.0
        except (TypeError, ValueError):
            mfe_f = 0.0
        if oc == "stopped_first":
            revenge += 1
        elif oc == "missed_tp_first" or mfe_f >= 0.5:
            missed += 1
        else:
            inconclusive += 1
    denom = max(1, n)
    return {
        "replay_sample_size": n,
        "missed_continuation_rate": round(missed / denom, 4),
        "revenge_prevention_rate": round(revenge / denom, 4),
        "inconclusive_rate": round(inconclusive / denom, 4),
        "note": "missed_continuation: TP first or MFE>=0.5R before SL (long, 1h replay). revenge: SL first.",
    }


def strict_bypass_performance(
    db: Session | None,
    portfolio_id: int | None,
    rows: list[dict],
    *,
    hours: float,
    now: datetime | None = None,
    strategy_name: str | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    window_rows = filter_rows_by_window(rows, hours=hours, now=now)
    sn_f = (strategy_name or "").strip() or None
    opened = [
        r
        for r in window_rows
        if str(r.get("event") or "") == "entry_opened"
        and (not sn_f or str(r.get("strategy_name") or "").strip() == sn_f)
        and (
            _payload(r).get("reentry_strict_bypass")
            or str(_payload(r).get("reentry_decision") or "").lower() == "allow_strict"
        )
    ]
    total = len(opened)
    win = loss = be = pending = 0
    if db is not None and portfolio_id is not None and opened:
        from core.portfolio.models import Trade

        for r in opened:
            pl = _payload(r)
            tid = pl.get("open_trade_id")
            if tid is None:
                pending += 1
                continue
            try:
                tid_i = int(tid)
            except (TypeError, ValueError):
                pending += 1
                continue
            ot = db.get(Trade, tid_i)
            if not ot or (ot.action or "").lower() != "open":
                pending += 1
                continue
            ct = db.scalar(
                select(Trade)
                .where(
                    Trade.portfolio_id == int(portfolio_id),
                    Trade.position_id == ot.position_id,
                    Trade.action == "close",
                )
                .order_by(Trade.created_at.desc())
                .limit(1)
            )
            if not ct:
                pending += 1
                continue
            pnl = float(ct.pnl_usd or 0)
            if pnl > 1e-6:
                win += 1
            elif pnl < -1e-6:
                loss += 1
            else:
                be += 1
    else:
        pending = total

    closed_n = win + loss + be
    wr = round(win / closed_n, 4) if closed_n else None
    return {
        "allow_strict_total": total,
        "allow_strict_win": win,
        "allow_strict_loss": loss,
        "allow_strict_be": be,
        "allow_strict_pending_or_no_trade_id": pending,
        "allow_strict_win_rate": wr,
    }


def assess_adaptive_reentry(
    *,
    reentry_annotated_events: int,
    strict_performance: dict[str, Any] | None,
    forward_replay: dict[str, Any] | None = None,
    missed_continuation_rate: float | None = None,
    revenge_prevention_rate: float | None = None,
    thresholds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Operational verdict: too_strict | too_loose | healthy | insufficient_sample.
    Uses replay rates when sample large enough; falls back to strict win rate.
    """
    th = {**DEFAULT_ASSESSMENT_THRESHOLDS, **(thresholds or {})}
    sp = strict_performance or {}
    win = int(sp.get("allow_strict_win") or 0)
    loss = int(sp.get("allow_strict_loss") or 0)
    be = int(sp.get("allow_strict_be") or 0)
    strict_closed = win + loss + be
    wr = sp.get("allow_strict_win_rate")
    fr = forward_replay or {}
    replay_n = int(fr.get("replay_sample_size") or 0)
    missed_raw = missed_continuation_rate if missed_continuation_rate is not None else fr.get("missed_continuation_rate")
    revenge_raw = revenge_prevention_rate if revenge_prevention_rate is not None else fr.get("revenge_prevention_rate")
    try:
        missed_f = float(missed_raw) if missed_raw is not None else None
    except (TypeError, ValueError):
        missed_f = None
    try:
        revenge_f = float(revenge_raw) if revenge_raw is not None else None
    except (TypeError, ValueError):
        revenge_f = None

    min_ev = int(th["min_reentry_events"])
    min_rp = int(th["min_replay_sample"])
    min_sc = int(th["min_strict_closed"])

    inputs_used: dict[str, Any] = {
        "reentry_annotated_events": int(reentry_annotated_events),
        "replay_sample_size": replay_n,
        "strict_closed_trades": strict_closed,
        "missed_continuation_rate": missed_f,
        "revenge_prevention_rate": revenge_f,
        "strict_win_rate": wr,
    }

    if reentry_annotated_events < min_ev:
        return {
            "adaptive_reentry_assessment": "insufficient_sample",
            "confidence": "none",
            "reasons": [f"Quá ít sự kiện re-entry trong cửa sổ ({reentry_annotated_events} < {min_ev})."],
            "inputs_used": inputs_used,
        }

    replay_ok = replay_n >= min_rp and missed_f is not None and revenge_f is not None
    strict_ok = strict_closed >= min_sc and wr is not None
    try:
        wr_f = float(wr) if wr is not None else None
    except (TypeError, ValueError):
        wr_f = None

    if not replay_ok and not strict_ok:
        return {
            "adaptive_reentry_assessment": "insufficient_sample",
            "confidence": "low",
            "reasons": [
                f"Cần replay đủ mẫu (≥{min_rp}) hoặc allow_strict đã đóng (≥{min_sc}) để kết luận vận hành."
            ],
            "inputs_used": inputs_used,
        }

    verdict = "healthy"
    reasons: list[str] = []
    confidence = "medium"

    if replay_ok:
        confidence = "high"
        m_hi = float(th["missed_strict_too_high"])
        r_lo = float(th["revenge_strict_too_low"])
        m_md = float(th["missed_moderate"])
        if missed_f is not None and missed_f >= m_hi:
            verdict = "too_strict"
            reasons.append(
                f"Chặn (block) có thể quá gắt: missed_continuation ≈ {missed_f:.0%} (≥{m_hi:.0%})."
            )
        elif revenge_f is not None and revenge_f < r_lo and missed_f is not None and missed_f < m_md:
            verdict = "too_loose"
            reasons.append(
                f"Ít bằng chứng cổng đang lọc SL: revenge_prevention ≈ {revenge_f:.0%} (<{r_lo:.0%}), missed thấp."
            )

    if strict_ok and wr_f is not None:
        w_lo = float(th["strict_win_rate_loose"])
        if wr_f < w_lo:
            if verdict == "healthy":
                verdict = "too_loose"
            reasons.append(f"Lệnh allow_strict đóng có win rate thấp ({wr_f:.0%} < {w_lo:.0%}).")
        elif verdict == "too_strict" and wr_f < w_lo:
            reasons.append(f"(Thêm) allow_strict win rate thấp ({wr_f:.0%}) — nên xem tách theo strategy.")

    if verdict == "healthy":
        if replay_ok:
            reasons.append("Replay + chỉ số strict trong vùng ổn (heuristic v1).")
            confidence = "high"
        elif strict_ok and wr_f is not None and wr_f >= float(th["strict_win_rate_ok"]):
            reasons.append("Strict win rate tốt; chưa có replay — chưa đánh giá missed/revenge.")
            confidence = "medium"
        elif not reasons:
            reasons.append("Chưa đủ tín hiệu mạnh; tiếp tục thu thập log / replay.")

    return {
        "adaptive_reentry_assessment": verdict,
        "confidence": confidence,
        "reasons": reasons,
        "inputs_used": inputs_used,
    }


def build_reentry_family_summaries(
    rows: list[dict],
    *,
    hours: float,
    db: Session | None = None,
    portfolio_id: int | None = None,
    fetch_klines: Callable[[str, int], list] | None = None,
    replay_max_per_family: int = 25,
    replay_max_total: int = 80,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    Per canonical strategy (MR / trend / breakout / sweep): aggregates + strict + optional replay + assessment.
    """
    out: dict[str, Any] = {}
    replay_budget = int(replay_max_total)
    for strat_key, short_label in REENTRY_STRATEGY_FAMILIES:
        core = aggregate_reentry_metrics(rows, hours=hours, now=now, strategy_name=strat_key)
        sp = strict_bypass_performance(
            db, portfolio_id, rows, hours=hours, now=now, strategy_name=strat_key
        )
        fr: dict[str, Any] | None = None
        missed = revenge = None
        if fetch_klines is not None and replay_budget > 0:
            block_rows = iter_reentry_block_reject_rows(
                rows, hours=hours, now=now, strategy_name=strat_key
            )
            use_n = min(int(replay_max_per_family), replay_budget)
            fr = forward_rates_from_block_replays(
                block_rows, fetch_klines=fetch_klines, max_replays=use_n
            )
            replay_budget -= int(fr.get("replay_sample_size") or 0)
            missed = fr.get("missed_continuation_rate")
            revenge = fr.get("revenge_prevention_rate")
        assessment = assess_adaptive_reentry(
            reentry_annotated_events=int(core.get("reentry_annotated_events") or 0),
            strict_performance=sp,
            forward_replay=fr,
            missed_continuation_rate=missed,
            revenge_prevention_rate=revenge,
        )
        out[strat_key] = {
            "label": short_label,
            "strategy_name": strat_key,
            "aggregate": {
                "reentry_annotated_events": core.get("reentry_annotated_events"),
                "decision_distribution": core.get("decision_distribution"),
                "cooldown_stats": core.get("cooldown_stats"),
            },
            "strict_performance": sp,
            "forward_replay": fr,
            "adaptive_reentry_assessment": assessment,
        }
    return out


def build_reentry_report(
    *,
    hours: float,
    log_path: Path | None = None,
    rows: list[dict] | None = None,
    db: Session | None = None,
    portfolio_id: int | None = None,
    fetch_klines: Callable[[str, int], list] | None = None,
    replay_max: int = 50,
    now: datetime | None = None,
) -> dict[str, Any]:
    rows = rows if rows is not None else load_decision_log_rows(log_path)
    core = aggregate_reentry_metrics(rows, hours=hours, now=now)
    strict_perf = strict_bypass_performance(db, portfolio_id, rows, hours=hours, now=now)
    out: dict[str, Any] = {
        "decision_distribution": core["decision_distribution"],
        "strict_performance": strict_perf,
        "missed_continuation_rate": None,
        "revenge_prevention_rate": None,
        "cooldown_stats": core["cooldown_stats"],
        "by_strategy": core["by_strategy"],
        "top_symbols": core["top_symbols"],
        "by_previous_exit_reason": core["by_previous_exit_reason"],
        "window_hours": core["window_hours"],
        "reentry_annotated_events": core["reentry_annotated_events"],
    }
    fr: dict[str, Any] | None = None
    if fetch_klines is not None:
        block_rows = iter_reentry_block_reject_rows(rows, hours=hours, now=now)
        fr = forward_rates_from_block_replays(block_rows, fetch_klines=fetch_klines, max_replays=replay_max)
        out["missed_continuation_rate"] = fr.get("missed_continuation_rate")
        out["revenge_prevention_rate"] = fr.get("revenge_prevention_rate")
        out["forward_replay"] = fr

    out["adaptive_reentry_assessment"] = assess_adaptive_reentry(
        reentry_annotated_events=int(core.get("reentry_annotated_events") or 0),
        strict_performance=strict_perf,
        forward_replay=fr,
        missed_continuation_rate=out.get("missed_continuation_rate"),
        revenge_prevention_rate=out.get("revenge_prevention_rate"),
    )

    out["by_strategy_family"] = build_reentry_family_summaries(
        rows,
        hours=hours,
        db=db,
        portfolio_id=portfolio_id,
        fetch_klines=fetch_klines,
        replay_max_per_family=max(8, min(30, replay_max // 4 or 8)),
        replay_max_total=max(replay_max, 40),
        now=now,
    )
    return out


def reentry_raw_log_table(rows: list[dict], *, hours: float, max_rows: int = 80, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    window_rows = filter_rows_by_window(rows, hours=hours, now=now)
    table: list[dict[str, Any]] = []
    for r in reversed(window_rows):
        if not row_has_reentry_fields(r):
            continue
        pl = _payload(r)
        table.append(
            {
                "ts": r.get("ts"),
                "event": r.get("event"),
                "symbol": r.get("symbol"),
                "strategy_name": r.get("strategy_name"),
                "reason_code": r.get("reason_code"),
                "reentry_decision": pl.get("reentry_decision"),
                "reentry_reason_code": pl.get("reentry_reason_code"),
                "reentry_strict_bypass": pl.get("reentry_strict_bypass"),
                "cooldown_effective_seconds": pl.get("cooldown_effective_seconds"),
                "time_since_last_exit_seconds": pl.get("time_since_last_exit_seconds"),
                "previous_trade_exit_reason": pl.get("previous_trade_exit_reason"),
            }
        )
        if len(table) >= max_rows:
            break
    return table
