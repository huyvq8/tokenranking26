"""Rollup v10 từ decision_log (read-only)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.observability.decision_log import _LOG_PATH as DECISION_LOG_PATH
from core.system_v10.gate_taxonomy import rollup_gate_groups_from_payloads, v10_attribution_for_reason_code


def _parse_ts(ts: Any) -> float | None:
    if isinstance(ts, (int, float)):
        return float(ts)
    if isinstance(ts, str) and ts.strip():
        try:
            from datetime import datetime, timezone

            s = ts.strip().replace("Z", "+00:00")
            d = datetime.fromisoformat(s)
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d.timestamp()
        except Exception:
            return None
    return None


def _tail_lines(path: Path, max_bytes: int = 6 * 1024 * 1024, max_lines: int = 120_000) -> list[str]:
    if not path.exists():
        return []
    try:
        size = path.stat().st_size
        if size > max_bytes:
            with open(path, "rb") as f:
                f.seek(size - max_bytes)
                raw = f.read().decode("utf-8", errors="replace")
        else:
            raw = path.read_text(encoding="utf-8")
    except Exception:
        return []
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    return lines[-max_lines:]


def rollup_entry_rejects_v10(
    *,
    log_path: Path | None = None,
    since_ts: float | None = None,
) -> dict[str, Any]:
    """
    Đếm entry_rejected theo v10_gate_group.
    Nếu dòng cũ chưa có v10_* trong payload, suy ra từ reason_code.
    """
    path = log_path or DECISION_LOG_PATH
    payloads: list[dict[str, Any]] = []
    total = 0
    for line in _tail_lines(path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if str(row.get("event") or "") != "entry_rejected":
            continue
        if since_ts is not None:
            t = _parse_ts(row.get("ts"))
            if t is not None and t < since_ts:
                continue
        total += 1
        pl = row.get("payload")
        if not isinstance(pl, dict):
            pl = {}
        pl = dict(pl)
        if not pl.get("v10_gate_group"):
            rc = row.get("reason_code") or pl.get("reason_code")
            pl.update(v10_attribution_for_reason_code(str(rc) if rc else None))
        payloads.append(pl)

    groups = rollup_gate_groups_from_payloads(payloads)
    trad_floor = sum(1 for p in payloads if p.get("v10_tradability_attribution") == "floor")
    return {
        "entry_rejected_matched_n": total,
        "v10_gate_group_counts": groups,
        "tradability_floor_tag_count": trad_floor,
    }
