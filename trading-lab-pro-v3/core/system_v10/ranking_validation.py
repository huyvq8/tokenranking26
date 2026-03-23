"""
System v10 Phase 3.5 — đối chiếu ranked opportunities (snapshot) với decision_log (read-only).
Không đổi routing / execution; chỉ aggregate cho báo cáo & dashboard.
"""
from __future__ import annotations

import time
from collections import Counter
from pathlib import Path
from typing import Any

from core.observability.token_opportunity_scanner_health import (
    filter_rows_since,
    load_decision_log_rows_recent,
)
from core.system_v10.scan_snapshot import read_system_v10_scan_snapshot

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_LOG = _ROOT / "data" / "decision_log.jsonl"

_GROUP_KEYS = (
    "all_strategy_top",
    "execution_scope_top",
    "missed_due_to_execution_scope",
)


def _pair_from_ranked_row(row: dict[str, Any]) -> tuple[str, str] | None:
    sym = str(row.get("symbol") or "").strip().upper()
    st = str(row.get("strategy") or row.get("strategy_name") or "").strip()
    if not sym or not st:
        return None
    return (sym, st)


def _pair_from_entry_row(r: dict[str, Any]) -> tuple[str, str] | None:
    sym = str(r.get("symbol") or "").strip().upper()
    st = str(r.get("strategy_name") or "").strip()
    if not sym or not st:
        return None
    return (sym, st)


def _slim_missed_row(m: dict[str, Any]) -> dict[str, Any]:
    p = _pair_from_ranked_row(m)
    out: dict[str, Any] = (
        {"symbol": p[0], "strategy": p[1]} if p else {}
    )
    out["final_opportunity_score"] = m.get("final_opportunity_score")
    out["strategy_score"] = m.get("strategy_score")
    return out


def _cycle_views(cycles: list[dict[str, Any]]) -> list[tuple[set[str], set[str], set[str]]]:
    out: list[tuple[set[str], set[str], set[str]]] = []
    for pl in cycles:
        scope = {str(x).strip() for x in (pl.get("strategy_scope_in_cycle") or []) if str(x).strip()}
        ev = {str(x).strip().upper() for x in (pl.get("evaluated_candidate_symbols") or []) if str(x).strip()}
        sig = {str(x).strip().upper() for x in (pl.get("signals_fired_symbols") or []) if str(x).strip()}
        out.append((scope, ev, sig))
    return out


def _count_entry_by_key(rows: list[dict[str, Any]], event: str) -> Counter[tuple[str, str]]:
    c: Counter[tuple[str, str]] = Counter()
    for r in rows:
        if str(r.get("event") or "") != event:
            continue
        k = _pair_from_entry_row(r)
        if k:
            c[k] += 1
    return c


def _top_counter(ct: Counter[str], n: int) -> list[dict[str, Any]]:
    return [{"key": k, "count": c} for k, c in ct.most_common(n)]


def _reject_aggregates_for_keys(
    entry_rej: list[dict[str, Any]],
    key_set: set[tuple[str, str]],
    *,
    top_n: int,
) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]]]:
    stage_ct: Counter[str] = Counter()
    reason_ct: Counter[str] = Counter()
    n = 0
    for r in entry_rej:
        k = _pair_from_entry_row(r)
        if not k or k not in key_set:
            continue
        n += 1
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        stg = str(pl.get("v10_blocking_stage") or pl.get("blocking_stage") or "").strip() or "UNKNOWN"
        stage_ct[stg] += 1
        rc = str(r.get("reason_code") or pl.get("reason_code") or "").strip() or "UNKNOWN"
        reason_ct[rc] += 1
    return n, _top_counter(stage_ct, top_n), _top_counter(reason_ct, top_n)


def _metrics_for_group(
    ranked_group: list[dict[str, Any]],
    cycle_views: list[tuple[set[str], set[str], set[str]]],
    open_by_key: Counter[tuple[str, str]],
    entry_rej: list[dict[str, Any]],
    *,
    top_reject_n: int,
) -> dict[str, Any]:
    keys: list[tuple[str, str]] = []
    for row in ranked_group:
        if not isinstance(row, dict):
            continue
        p = _pair_from_ranked_row(row)
        if p:
            keys.append(p)
    key_set = set(keys)

    raw_total = 0
    sig_total = 0
    for sym, strat in keys:
        for scope, ev, sig in cycle_views:
            if strat not in scope:
                continue
            if sym in ev:
                raw_total += 1
            if sym in sig:
                sig_total += 1

    opened_total = sum(open_by_key[k] for k in keys)
    rej_total, top_stages, top_reasons = _reject_aggregates_for_keys(
        entry_rej, key_set, top_n=top_reject_n
    )

    return {
        "ranked_keys_n": len(keys),
        "appeared_in_raw_candidates_count": raw_total,
        "appeared_in_signals_fired_count": sig_total,
        "appeared_in_entry_opened_count": opened_total,
        "appeared_in_entry_rejected_count": rej_total,
        "top_reject_stages": top_stages,
        "top_reject_reason_codes": top_reasons,
    }


def _top_ranked_but_blocked(
    execution_scope_top: list[dict[str, Any]],
    open_by_key: Counter[tuple[str, str]],
    rej_by_key: Counter[tuple[str, str]],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in execution_scope_top:
        if not isinstance(row, dict):
            continue
        p = _pair_from_ranked_row(row)
        if not p:
            continue
        oc = int(open_by_key.get(p, 0))
        rc = int(rej_by_key.get(p, 0))
        if oc == 0 and rc > 0:
            item = dict(row)
            item["phase35_entry_opened_n"] = oc
            item["phase35_entry_rejected_n"] = rc
            out.append(item)
    out.sort(
        key=lambda x: (
            -float(x.get("final_opportunity_score") or 0),
            -float(x.get("strategy_score") or 0),
            str(x.get("symbol") or ""),
            str(x.get("strategy") or ""),
        )
    )
    return out[:limit]


def _split_rows_by_event(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    cycles: list[dict[str, Any]] = []
    entry_rej: list[dict[str, Any]] = []
    entry_open: list[dict[str, Any]] = []
    for r in rows:
        ev = str(r.get("event") or "").strip()
        if ev == "cycle_execution_summary":
            pl = r.get("payload")
            if isinstance(pl, dict):
                cycles.append(pl)
        elif ev == "entry_rejected":
            entry_rej.append(r)
        elif ev == "entry_opened":
            entry_open.append(r)
    return cycles, entry_rej, entry_open


def build_ranking_validation_report(
    *,
    snapshot: dict[str, Any] | None = None,
    decision_log_path: Path | None = None,
    windows_hours: tuple[int, ...] = (24, 168),
    top_reject_n: int = 12,
    top_blocked_n: int = 15,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """
    Đối chiếu ranked_opportunities trong scan snapshot với decision_log (24h / 7d mặc định).
    Signals fired: symbol ∈ signals_fired_symbols và strategy ∈ strategy_scope_in_cycle (xem doc — hạn chế đa-strategy/cycle).
    """
    snap = snapshot if snapshot is not None else read_system_v10_scan_snapshot()
    if not isinstance(snap, dict):
        return {"ok": False, "error": "no_snapshot", "windows": {}}

    ro = ((snap.get("scanner") or {}).get("ranked_opportunities") if isinstance(snap.get("scanner"), dict) else None)
    if not isinstance(ro, dict) or not any(ro.get(k) for k in _GROUP_KEYS):
        return {"ok": False, "error": "no_ranked_opportunities", "windows": {}}

    log_path = decision_log_path or _DEFAULT_LOG
    all_rows = load_decision_log_rows_recent(log_path)
    t0 = float(now_ts if now_ts is not None else time.time())

    windows_out: dict[str, Any] = {}
    top_blocked_by_label: dict[str, Any] = {}
    missed_highlight_by_label: dict[str, Any] = {}

    ex_top = ro.get("execution_scope_top") if isinstance(ro.get("execution_scope_top"), list) else []
    missed_rows = ro.get("missed_due_to_execution_scope") if isinstance(ro.get("missed_due_to_execution_scope"), list) else []

    for hours in windows_hours:
        label = f"{hours}h" if hours < 48 else ("7d" if hours == 168 else f"{hours}h")
        cutoff = t0 - float(hours) * 3600.0
        rows_w = filter_rows_since(all_rows, cutoff)
        cycles, entry_rej, _ = _split_rows_by_event(rows_w)
        cv = _cycle_views(cycles)
        open_by_key = _count_entry_by_key(rows_w, "entry_opened")
        rej_by_key = _count_entry_by_key(rows_w, "entry_rejected")

        per_group: dict[str, Any] = {}
        for gk in _GROUP_KEYS:
            grp = ro.get(gk)
            ranked_group = list(grp) if isinstance(grp, list) else []
            per_group[gk] = _metrics_for_group(
                ranked_group,
                cv,
                open_by_key,
                entry_rej,
                top_reject_n=top_reject_n,
            )
        windows_out[label] = per_group

        top_blocked_by_label[label] = _top_ranked_but_blocked(
            [x for x in ex_top if isinstance(x, dict)],
            open_by_key,
            rej_by_key,
            limit=top_blocked_n,
        )
        missed_highlight_by_label[label] = {
            "group_metrics": per_group.get("missed_due_to_execution_scope"),
            "sample_rows": [
                _slim_missed_row(m)
                for m in (missed_rows[: min(20, len(missed_rows))] if isinstance(missed_rows, list) else [])
                if isinstance(m, dict)
            ],
        }

    return {
        "ok": True,
        "generated_at_unix": int(t0),
        "snapshot_written_at_unix": snap.get("written_at_unix"),
        "windows_hours": list(windows_hours),
        "windows": windows_out,
        "top_ranked_but_blocked": top_blocked_by_label,
        "missed_due_to_scope": missed_highlight_by_label,
        "comment_signals_proxy": (
            "signals_fired: chỉ có symbols trong cycle summary; khớp strategy qua strategy_scope_in_cycle. "
            "Nếu một cycle có nhiều strategy trong scope và cùng symbol fire, không tách được từ log — xem doc."
        ),
    }


__all__ = ["build_ranking_validation_report", "_GROUP_KEYS"]
