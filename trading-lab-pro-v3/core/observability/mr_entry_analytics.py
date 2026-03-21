"""
Báo cáo MR rejects từ decision_log.jsonl: đếm 24h/7d, near-miss table, (tuỳ chọn) forward replay.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parent.parent.parent
_LOG_PATH = _ROOT / "data" / "decision_log.jsonl"

MR_REJECT_CODES = frozenset({"CANDIDATE_LOW_PLANNED_R", "MR_NO_REVERSAL_CONFIRMATION"})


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


def iter_mr_reject_rows(log_path: Path | None = None) -> list[dict[str, Any]]:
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
            row = json.loads(line)
        except Exception:
            continue
        if str(row.get("event") or "") != "entry_rejected":
            continue
        if str(row.get("strategy_name") or "") != "mean_reversion":
            continue
        rc = str(row.get("reason_code") or "")
        if rc not in MR_REJECT_CODES:
            continue
        out.append(row)
    return out


def summarize_mr_rejects(rows: list[dict], *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    cut24 = now - timedelta(hours=24)
    cut7d = now - timedelta(days=7)
    c24: dict[str, int] = defaultdict(int)
    c7d: dict[str, int] = defaultdict(int)
    for r in rows:
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None:
            continue
        rc = str(r.get("reason_code") or "")
        if dt >= cut7d:
            c7d[rc] += 1
        if dt >= cut24:
            c24[rc] += 1
    return {
        "count_24h": dict(c24),
        "count_7d": dict(c7d),
        "total_rows_scanned": len(rows),
    }


def near_miss_table(
    rows: list[dict],
    *,
    now: datetime | None = None,
    max_rows: int = 200,
    quotes_change_24h: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    cut7d = now - timedelta(days=7)
    table: list[dict[str, Any]] = []
    for r in reversed(rows):
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None or dt < cut7d:
            continue
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        rc = str(r.get("reason_code") or "")
        sym = str(r.get("symbol") or "")
        native = pl.get("native_signal") if isinstance(pl.get("native_signal"), dict) else {}
        regime = native.get("regime") or "—"
        qmap = quotes_change_24h or {}
        change_24h = qmap.get(sym.strip().upper())
        pr = pl.get("planned_r_multiple")
        minr = pl.get("min_candidate_r_multiple")
        dist = pl.get("distance_to_planned_r_threshold")
        if dist is None and pr is not None and minr is not None:
            try:
                dist = round(float(minr) - float(pr), 4)
            except (TypeError, ValueError):
                dist = None
        rev_status = "—"
        if rc == "MR_NO_REVERSAL_CONFIRMATION":
            rd = pl.get("reversal_diagnostics")
            if isinstance(rd, dict):
                flags = rd.get("flags")
                if isinstance(flags, dict):
                    rev_status = ",".join(k for k, v in flags.items() if v) or "none_true"
                else:
                    rev_status = "no_flags"
        row_out = {
            "ts": r.get("ts"),
            "symbol": sym,
            "reason_code": rc,
            "planned_R": pr,
            "min_required_R": minr,
            "distance_to_threshold": dist,
            "reversal_confirmation_status": rev_status,
            "regime": regime,
            "change_24h_pct": change_24h,
            "entry_price": pl.get("entry_price"),
        }
        table.append(row_out)
        if len(table) >= max_rows:
            break
    return table


def forward_replay_summary(
    rows: list[dict],
    *,
    fetch_klines: Callable[[str, int], list],
    max_replays: int = 40,
) -> dict[str, Any]:
    from core.observability.mr_forward_replay import replay_mr_reject_row

    by_q: dict[str, int] = defaultdict(int)
    by_out: dict[str, int] = defaultdict(int)
    n = 0
    for r in reversed(rows):
        if n >= max_replays:
            break
        rep = replay_mr_reject_row(r, fetch_klines=fetch_klines)
        if rep.get("skipped"):
            continue
        n += 1
        by_out[str(rep.get("forward_outcome") or "")] += 1
        by_q[str(rep.get("reject_quality_hint") or "")] += 1
    return {
        "replays_attempted": n,
        "by_forward_outcome": dict(by_out),
        "by_quality_hint": dict(by_q),
        "note": f"Sample up to {max_replays} most recent MR rejects with klines fetch (Binance).",
    }
