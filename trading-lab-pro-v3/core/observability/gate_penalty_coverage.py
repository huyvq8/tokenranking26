"""
So khớp reason_code từ decision_log với penalty_engine.gates (paper → production).
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core.observability.anti_freeze_metrics import load_anti_freeze_config
from core.observability.gate_code_registry import (
    ALL_REGISTRY_GATE_CODES,
    CONTEXT_GATE_REASON_CODES,
    PLANNED_R_GATE_CODES,
)
from core.observability.penalty_engine import load_penalty_engine_config

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_LOG = _ROOT / "data" / "decision_log.jsonl"


def _parse_ts(s: str | None) -> datetime | None:
    if not s or not isinstance(s, str):
        return None
    try:
        x = s.strip().replace("Z", "+00:00")
        d = datetime.fromisoformat(x)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except Exception:
        return None


def iter_decision_rows(
    path: Path | None = None,
    *,
    max_lines: int = 120_000,
) -> list[dict[str, Any]]:
    p = path or _DEFAULT_LOG
    if not p.exists():
        return []
    try:
        raw = p.read_text(encoding="utf-8")
    except Exception:
        return []
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()][-max_lines:]
    out: list[dict[str, Any]] = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except Exception:
            continue
    return out


def collect_gate_codes_seen(
    rows: list[dict[str, Any]],
    *,
    since: datetime | None = None,
) -> Counter[str]:
    """
    Đếm reason_code từ entry_rejected + entry_gate_soft_fail (payload hoặc top-level).
    """
    c: Counter[str] = Counter()
    for r in rows:
        dt = _parse_ts(str(r.get("ts") or ""))
        if since is not None and (dt is None or dt < since):
            continue
        ev = str(r.get("event") or "")
        if ev not in ("entry_rejected", "entry_gate_soft_fail"):
            continue
        rc = str(r.get("reason_code") or "").strip()
        if not rc:
            pl = r.get("payload")
            if isinstance(pl, dict):
                rc = str(pl.get("reason_code") or "").strip()
        if not rc:
            continue
        if (
            rc.startswith("CONTEXT_GATE_")
            or rc.startswith("ENTRY_")
            or rc in PLANNED_R_GATE_CODES
        ):
            c[rc] += 1
    return c


def build_penalty_coverage_report(
    *,
    hours_24: bool = True,
    hours_168: bool = True,
    log_path: Path | None = None,
    af_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    rows = iter_decision_rows(log_path)
    root = af_cfg if af_cfg is not None else load_anti_freeze_config()
    pe = load_penalty_engine_config(root)
    gate_keys = set(pe.get("gates", {}).keys()) if isinstance(pe.get("gates"), dict) else set()

    def window(h: float) -> dict[str, Any]:
        since = now - timedelta(hours=h)
        seen = collect_gate_codes_seen(rows, since=since)
        distinct_seen = set(seen.keys())
        context_seen = {x for x in distinct_seen if x.startswith("CONTEXT_GATE_")}
        mapped = {x for x in distinct_seen if x in gate_keys}
        seen_not_configured = distinct_seen - gate_keys
        configured_not_seen = gate_keys - distinct_seen
        registry_context = set(CONTEXT_GATE_REASON_CODES)
        missing_from_registry = context_seen - registry_context
        return {
            "hours": h,
            "since_utc": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "distinct_codes_seen": sorted(distinct_seen),
            "counts_by_code": dict(seen.most_common(200)),
            "context_gate_codes_in_registry": sorted(registry_context),
            "context_seen_not_in_registry": sorted(missing_from_registry),
            "penalty_gates_configured": sorted(gate_keys),
            "mapped_seen_to_config": sorted(mapped),
            "seen_but_not_in_penalty_gates": sorted(seen_not_configured),
            "in_penalty_gates_but_not_seen_in_window": sorted(configured_not_seen),
            "note": "Khi penalty_engine.enabled=true, mã seen_but_not_in_penalty_gates vẫn hard-fail.",
        }

    out: dict[str, Any] = {
        "penalty_engine_enabled": bool(pe.get("enabled")),
        "registry_all_gate_codes_count": len(ALL_REGISTRY_GATE_CODES),
    }
    if hours_24:
        out["last_24h"] = window(24.0)
    if hours_168:
        out["last_7d"] = window(168.0)
    return out
