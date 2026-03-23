"""
Observability-only: Universe v9 + shortlist + execution funnel vs decision_log.
Không thay đổi hành vi trade — chỉ đọc snapshot, JSONL, config.
"""
from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_DECISION_LOG = _ROOT / "data" / "decision_log.jsonl"
_TAIL_BYTES = 8 * 1024 * 1024


def _parse_decision_ts(row: dict[str, Any]) -> float | None:
    ts = row.get("ts")
    if isinstance(ts, (int, float)):
        return float(ts)
    if isinstance(ts, str) and ts.strip():
        try:
            s = ts.strip().replace("Z", "+00:00")
            d = datetime.fromisoformat(s)
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d.timestamp()
        except Exception:
            return None
    return None


def _read_decision_log_raw(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        size = path.stat().st_size
        if size > _TAIL_BYTES:
            with open(path, "rb") as f:
                f.seek(size - _TAIL_BYTES)
                return f.read().decode("utf-8", errors="replace")
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def load_decision_log_rows_recent(path: Path | None = None, *, max_lines: int = 200_000) -> list[dict[str, Any]]:
    p = path or _DEFAULT_DECISION_LOG
    raw = _read_decision_log_raw(p)
    out: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out[-max_lines:]


def filter_rows_since(rows: list[dict[str, Any]], cutoff_ts: float) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rows:
        t = _parse_decision_ts(r)
        if t is not None and t >= cutoff_ts:
            out.append(r)
    return out


def _top_counter(ct: Counter[str], n: int) -> list[dict[str, Any]]:
    return [{"key": k, "count": c} for k, c in ct.most_common(n)]


def aggregate_decision_log_window(
    rows: list[dict[str, Any]],
    *,
    cutoff_ts: float,
) -> dict[str, Any]:
    rows_w = filter_rows_since(rows, cutoff_ts)
    cycles: list[dict[str, Any]] = []
    entry_rej: list[dict[str, Any]] = []
    entry_open: list[dict[str, Any]] = []
    for r in rows_w:
        ev = str(r.get("event") or "").strip()
        if ev == "cycle_execution_summary":
            pl = r.get("payload")
            if isinstance(pl, dict):
                cycles.append(pl)
        elif ev == "entry_rejected":
            entry_rej.append(r)
        elif ev == "entry_opened":
            entry_open.append(r)

    n_c = len(cycles)
    sum_eval = sum(int(c.get("evaluated_strategy_rows_total") or 0) for c in cycles)
    sum_raw = sum(int(c.get("raw_candidates_count") or c.get("candidate_rows_after_strategy_filter") or 0) for c in cycles)
    sum_sig = sum(int(c.get("signals_fired_count") or 0) for c in cycles)
    sum_open = sum(int(c.get("opened_count") or 0) for c in cycles)
    sum_rej = sum(int(c.get("rejected_count") or 0) for c in cycles)

    sig_syms: Counter[str] = Counter()
    open_syms: Counter[str] = Counter()
    sample_rej_codes: Counter[str] = Counter()
    for c in cycles:
        for s in c.get("signals_fired_symbols") or []:
            su = str(s).strip().upper()
            if su:
                sig_syms[su] += 1
        for s in c.get("opened_symbols") or []:
            su = str(s).strip().upper()
            if su:
                open_syms[su] += 1
        for row in c.get("rejected_symbols_sample") or []:
            if not isinstance(row, dict):
                continue
            rc = str(row.get("reason_code") or "").strip() or "UNKNOWN"
            sample_rej_codes[rc] += 1

    entry_rej_codes: Counter[str] = Counter()
    for r in entry_rej:
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        code = str(r.get("reason_code") or pl.get("reason_code") or "").strip() or "UNKNOWN"
        entry_rej_codes[code] += 1

    cycles_raw_pos_sig0 = 0
    cycles_sig_pos_open0 = 0
    for c in cycles:
        raw_n = int(c.get("raw_candidates_count") or c.get("candidate_rows_after_strategy_filter") or 0)
        sig_n = int(c.get("signals_fired_count") or 0)
        op_n = int(c.get("opened_count") or 0)
        if raw_n > 0 and sig_n == 0:
            cycles_raw_pos_sig0 += 1
        if sig_n > 0 and op_n == 0:
            cycles_sig_pos_open0 += 1

    return {
        "cycle_execution_summary_events_n": n_c,
        "sum_evaluated_strategy_rows": sum_eval,
        "sum_raw_candidates": sum_raw,
        "sum_signals_fired": sum_sig,
        "sum_opened": sum_open,
        "sum_rejected": sum_rej,
        "entry_opened_events_n": len(entry_open),
        "entry_rejected_events_n": len(entry_rej),
        "top_signals_fired_symbols": _top_counter(sig_syms, 15),
        "top_opened_symbols": _top_counter(open_syms, 15),
        "top_reason_codes_rejected_sample": _top_counter(sample_rej_codes, 15),
        "top_reason_codes_entry_rejected": _top_counter(entry_rej_codes, 15),
        "cycles_with_raw_candidates_but_zero_signals": cycles_raw_pos_sig0,
        "cycles_with_signals_but_zero_opens": cycles_sig_pos_open0,
    }


def _excluded_reason_rollup(excluded: list[Any]) -> list[dict[str, Any]]:
    ct: Counter[str] = Counter()
    for item in excluded:
        if not isinstance(item, dict):
            continue
        for code in item.get("reason_codes") or []:
            s = str(code).strip()
            if s:
                ct[s] += 1
    return _top_counter(ct, 20)


def _shortlist_counts(strategy_shortlists: Any) -> dict[str, int]:
    if not isinstance(strategy_shortlists, dict):
        return {}
    out: dict[str, int] = {}
    for k, v in strategy_shortlists.items():
        if isinstance(v, list):
            out[str(k)] = len(v)
        else:
            out[str(k)] = 0
    return out


def build_token_opportunity_scanner_health_report(
    *,
    decision_log_path: Path | None = None,
    snapshot_override: dict[str, Any] | None = None,
    hours_windows: tuple[float, ...] = (24.0, 168.0),
) -> dict[str, Any]:
    now = time.time()
    from core.universe.config_load import load_universe_config, universe_engine_enabled
    from core.universe.acceptance_metrics import rollup_acceptance_window
    from core.universe.service import read_universe_snapshot, snapshot_execution_ok

    engine_on = bool(universe_engine_enabled())
    ucfg = load_universe_config()
    snap = snapshot_override if snapshot_override is not None else read_universe_snapshot()

    snap_age: int | None = None
    exec_n = 0
    funnel_static: dict[str, Any] = {}
    shortlist_counts: dict[str, int] = {}
    top_excluded: list[dict[str, Any]] = []
    degraded = False
    degraded_reasons: list[str] = []

    if isinstance(snap, dict):
        ts = int(snap.get("updated_at_unix") or 0)
        if ts:
            snap_age = max(0, int(now) - ts)
        xs = snap.get("execution_symbols")
        exec_n = len(xs) if isinstance(xs, list) else 0
        degraded = bool(snap.get("degraded"))
        degraded_reasons = [str(x) for x in (snap.get("degraded_reasons") or []) if x]
        summ = snap.get("universe_summary") if isinstance(snap.get("universe_summary"), dict) else {}
        funnel_static = {
            "perpetual_symbols_count": summ.get("perpetual_symbols_count"),
            "ticker_rows_indexed": summ.get("ticker_rows_indexed"),
            "eligible_liquidity_count": summ.get("eligible_liquidity_count"),
            "pre_rank_pool_size": summ.get("pre_rank_pool_size"),
            "deep_scan_1h_n": summ.get("deep_scan_1h_n"),
            "deep_scan_15m_n": summ.get("deep_scan_15m_n"),
            "scored_symbols_n": summ.get("scored_symbols_n"),
            "dynamic_candidates_passing_any_strategy_n": summ.get("dynamic_candidates_passing_any_strategy_n"),
            "dynamic_candidates_filtered_by_scope_count": summ.get("dynamic_candidates_filtered_by_scope_count"),
            "runtime_strategy_scope_mode": summ.get("runtime_strategy_scope_mode"),
            "single_strategy_mode_active": summ.get("single_strategy_mode_active"),
            "degrade_level": summ.get("degrade_level"),
            "klines_fetched": summ.get("klines_fetched"),
            "kline_fail_fraction": summ.get("kline_fail_fraction"),
            "execution_symbols_n": exec_n,
            "manual_symbols_n": len(snap.get("manual_symbols") or []) if isinstance(snap.get("manual_symbols"), list) else 0,
            "dynamic_symbols_n": len(snap.get("dynamic_symbols") or []) if isinstance(snap.get("dynamic_symbols"), list) else 0,
        }
        ssl = snap.get("strategy_shortlists")
        shortlist_counts = _shortlist_counts(ssl)
        exc = snap.get("excluded_samples") or []
        top_excluded = _excluded_reason_rollup(exc if isinstance(exc, list) else [])

    log_path = decision_log_path or _DEFAULT_DECISION_LOG
    all_rows = load_decision_log_rows_recent(log_path)

    acceptance_rollups: dict[str, Any] = {}
    for h in hours_windows:
        key = f"{int(h)}h" if h < 72 else f"{int(h / 24)}d"
        try:
            acceptance_rollups[key] = rollup_acceptance_window(hours=float(h))
        except Exception:
            acceptance_rollups[key] = {"error": True}

    decision_windows: dict[str, Any] = {}
    for h in hours_windows:
        key = f"{int(h)}h" if h < 72 else f"{int(h / 24)}d"
        cutoff = now - h * 3600.0
        decision_windows[key] = aggregate_decision_log_window(all_rows, cutoff_ts=cutoff)

    exec_ok = bool(snapshot_execution_ok(snap)) if isinstance(snap, dict) else False
    warn_sec = int(ucfg.get("max_snapshot_age_warn_seconds") or 600)
    stale = (snap_age is not None and snap_age > warn_sec) if snap_age is not None else True

    ur_24 = acceptance_rollups.get("24h") or {}
    ur_n_24 = int(ur_24.get("universe_refresh_n") or 0)
    cy_n_24 = int(ur_24.get("cycle_tick_n") or 0)
    opens_24 = int((decision_windows.get("24h") or {}).get("sum_opened") or 0)
    entry_open_24 = int((decision_windows.get("24h") or {}).get("entry_opened_events_n") or 0)
    passing_latest = funnel_static.get("dynamic_candidates_passing_any_strategy_n")
    scored_latest = funnel_static.get("scored_symbols_n")

    scenario = {
        "scanner_universe_engine_off": not engine_on,
        "no_universe_refresh_events_24h": engine_on and ur_n_24 == 0,
        "snapshot_missing_or_unreadable": snap is None,
        "execution_symbols_empty": engine_on and not exec_ok,
        "snapshot_stale": engine_on and stale and exec_ok,
        "snapshot_degraded": degraded,
        "deep_scan_zero_scored_symbols": (
            scored_latest is not None and int(scored_latest or 0) == 0 and engine_on and exec_ok
        ),
        "zero_passing_strategy_fit_latest_snapshot": (
            passing_latest is not None and int(passing_latest or 0) == 0 and engine_on
        ),
        "worker_cycles_logged_24h": cy_n_24,
        "post_shortlist_gate_pressure_24h": (
            (decision_windows.get("24h") or {}).get("sum_rejected", 0) > 0
            or (decision_windows.get("24h") or {}).get("cycles_with_signals_but_zero_opens", 0) > 0
        ),
        "opened_positions_in_cycle_summaries_24h": opens_24 > 0,
        "entry_opened_events_24h": entry_open_24,
    }

    lines: list[str] = []
    if not engine_on:
        lines.append(
            "Universe engine (config/universe.active.json) đang **tắt** — pipeline v9 không chạy; "
            "execution_symbols có thể đến từ legacy watchlist.txt + MR scout (xem get_effective_execution_watchlist)."
        )
    elif scenario["no_universe_refresh_events_24h"]:
        lines.append(
            "Engine bật nhưng **24h không có** sự kiện `universe_refresh` trong `universe_acceptance_events.jsonl` — "
            "kiểm tra worker chạy job refresh hoặc `acceptance_events_enabled`."
        )
    if scenario["snapshot_missing_or_unreadable"]:
        lines.append("Thiếu hoặc không đọc được `data/universe_snapshot.json`.")
    elif scenario["execution_symbols_empty"]:
        lines.append(
            "**execution_symbols rỗng** — cycle có thể không có symbol để đánh; scanner/merge đã chạy nhưng không đưa symbol vào thực thi."
        )
    if scenario["snapshot_stale"]:
        lines.append(f"Snapshot có thể **cũ** (age > {warn_sec}s) — universe có thể lệch thị trường hiện tại.")
    if scenario["snapshot_degraded"]:
        lines.append(f"Snapshot **degraded**: {degraded_reasons[:5] or 'unknown'}")
    if engine_on and exec_ok:
        if scenario["deep_scan_zero_scored_symbols"]:
            lines.append(
                "Deep scan: **scored_symbols_n = 0** — không có symbol được chấm fit sau kline (rate budget tắt scan hoặc lỗi kline)."
            )
        elif scenario["zero_passing_strategy_fit_latest_snapshot"]:
            lines.append(
                "Có scored nhưng **không symbol nào vượt ngưỡng strategy** (passing_any_strategy = 0) — chỉ manual/pin mới vào execution."
            )
    dw24 = decision_windows.get("24h") or {}
    if cy_n_24 > 0:
        if int(dw24.get("cycles_with_raw_candidates_but_zero_signals") or 0) > 0:
            lines.append(
                "Một số cycle có **raw_candidates > 0** nhưng **signals_fired = 0** — gate trước/ trong evaluate (bot-edge, token route, v.v.)."
            )
        if int(dw24.get("cycles_with_signals_but_zero_opens") or 0) > 0:
            lines.append(
                "Có cycle **đã fire signal** nhưng **opened = 0** — tầng risk/sizing/entry guard chặn sau shortlist."
            )
        if int(dw24.get("sum_rejected") or 0) > 0 and opens_24 == 0:
            lines.append(
                "24h: có **rejected** trong cycle summary, **opened cycle-summary = 0** — xem top reason codes (sample + entry_rejected)."
            )
    if opens_24 > 0 or entry_open_24 > 0:
        lines.append("**Có mở lệnh** trong cửa sổ 24h (cycle summary và/hoặc entry_opened log).")
    if not lines:
        lines.append(
            "Không phát hiện bất thường rõ từ snapshot + JSONL — xem bảng funnel và top symbols/reasons chi tiết."
        )

    last_cycle: dict[str, Any] | None = None
    for r in reversed(all_rows):
        if str(r.get("event") or "").strip() == "cycle_execution_summary":
            pl = r.get("payload")
            if isinstance(pl, dict):
                last_cycle = pl
            break

    return {
        "generated_at_unix": int(now),
        "universe_engine_enabled": engine_on,
        "refresh_seconds_config": int(ucfg.get("refresh_seconds") or 0) or None,
        "snapshot_present": snap is not None,
        "snapshot_execution_ok": exec_ok,
        "snapshot_age_seconds": snap_age,
        "snapshot_degraded": degraded,
        "snapshot_degraded_reasons": degraded_reasons,
        "funnel_from_snapshot": funnel_static,
        "strategy_shortlist_symbol_counts": shortlist_counts,
        "top_excluded_reason_codes_snapshot": top_excluded,
        "acceptance_rollups": acceptance_rollups,
        "decision_log_windows": decision_windows,
        "latest_cycle_execution_summary": last_cycle,
        "scenario_flags": scenario,
        "final_interpretation": lines,
    }
