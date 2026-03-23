"""
Anti-freeze observability: gate outcome vocabulary + cycle reject breakdown.
Spec: docs/v9/anti_freeze_adaptive_execution.md (§1.B, §11).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

_ROOT = Path(__file__).resolve().parent.parent.parent
_CFG_PATH = _ROOT / "config" / "anti_freeze.v1.json"

GATE_PASS = "pass"
GATE_SOFT_FAIL = "soft_fail"
GATE_HARD_FAIL = "hard_fail"
GateOutcome = Literal["pass", "soft_fail", "hard_fail"]


def load_anti_freeze_config() -> dict[str, Any]:
    if not _CFG_PATH.exists():
        return {"enabled": False}
    try:
        raw = json.loads(_CFG_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {"enabled": False}
    except Exception:
        return {"enabled": False}


def reject_severity(reason_code: str | None, cfg: dict[str, Any] | None = None) -> Literal["hard", "soft"]:
    """
    Classify entry pipeline rejects for freeze diagnostics.
    Unknown codes default to **soft** (policy / quality) so high hard_block + high raw
    flags exchange/data issues rather than over-filtering.
    """
    rc = (reason_code or "").strip()
    if not rc:
        return "soft"
    root = cfg if cfg is not None else load_anti_freeze_config()
    rcfg = (root.get("reject_classification") or {}) if isinstance(root, dict) else {}
    hard = {str(x).strip() for x in (rcfg.get("hard_reason_codes") or []) if x}
    soft = {str(x).strip() for x in (rcfg.get("soft_reason_codes") or []) if x}
    if rc in hard:
        return "hard"
    if rc in soft:
        return "soft"
    if rc.startswith("CONTEXT_GATE_") and rc not in ("CONTEXT_GATES_PASS",):
        return "soft"
    if rc.startswith("SIZING_") or rc.startswith("BELOW_") or rc.startswith("ZERO_"):
        return "hard"
    return "soft"


def summarize_reject_breakdown(
    rejected_signals: list[dict[str, Any]],
    *,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    hard = soft = 0
    by_code_hard: dict[str, int] = {}
    by_code_soft: dict[str, int] = {}
    for r in rejected_signals:
        rc = str(r.get("reason_code") or "").strip() or "UNKNOWN"
        sev = reject_severity(rc, cfg)
        if sev == "hard":
            hard += 1
            by_code_hard[rc] = by_code_hard.get(rc, 0) + 1
        else:
            soft += 1
            by_code_soft[rc] = by_code_soft.get(rc, 0) + 1
    return {
        "hard_blocked_count": hard,
        "soft_blocked_count": soft,
        "hard_by_reason_code": dict(sorted(by_code_hard.items(), key=lambda x: -x[1])[:20]),
        "soft_by_reason_code": dict(sorted(by_code_soft.items(), key=lambda x: -x[1])[:20]),
    }


def reject_learning_summary(
    rejected_signals: list[dict[str, Any]],
    *,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Soft vs hard counts + top codes for freeze / policy tuning (§11)."""
    br = summarize_reject_breakdown(rejected_signals, cfg=cfg)
    return {
        "soft_blocked_count": br["soft_blocked_count"],
        "hard_blocked_count": br["hard_blocked_count"],
        "top_soft_codes": dict(list(br.get("soft_by_reason_code", {}).items())[:8]),
        "top_hard_codes": dict(list(br.get("hard_by_reason_code", {}).items())[:8]),
    }


def _parse_ts_row(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        x = ts.strip().replace("Z", "+00:00")
        d = datetime.fromisoformat(x)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except Exception:
        return None


def _raw_from_payload(pl: dict[str, Any]) -> int:
    for k in ("raw_candidates_count", "candidate_rows_after_strategy_filter"):
        n = pl.get(k)
        try:
            return int(n) if n is not None else 0
        except (TypeError, ValueError):
            continue
    return 0


def _sig_fired_from_payload(pl: dict[str, Any]) -> int:
    n = pl.get("signals_fired_count")
    try:
        return int(n) if n is not None else 0
    except (TypeError, ValueError):
        return 0


def stale_candidate_freeze_warning(
    decision_rows: list[dict[str, Any]],
    *,
    hours: float = 4.0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    True when every cycle_execution_summary in the last `hours` window has
    signals_fired_count==0 while at least one cycle had raw_candidates_count>0.
    Mirrors no_trade_watchdog stale trigger for dashboard alert.
    """
    now = now or datetime.now(timezone.utc)
    cut = now - timedelta(hours=float(hours))
    in_win: list[tuple[datetime, dict[str, Any]]] = []
    for r in decision_rows:
        if str(r.get("event") or "") != "cycle_execution_summary":
            continue
        dt = _parse_ts_row(str(r.get("ts") or ""))
        if dt is None or dt < cut:
            continue
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        in_win.append((dt, pl))
    if not in_win:
        return {"active": False, "reason": "no_summaries_in_window", "hours": float(hours)}
    max_raw = 0
    for _dt, pl in in_win:
        max_raw = max(max_raw, _raw_from_payload(pl))
        if _sig_fired_from_payload(pl) > 0:
            return {"active": False, "reason": "had_signals_fired", "hours": float(hours)}
    active = max_raw > 0
    return {
        "active": bool(active),
        "reason": "stale_candidates_no_fired_signals" if active else "zero_raw_candidates",
        "hours": float(hours),
        "cycles_in_window": len(in_win),
        "max_raw_candidates_in_window": int(max_raw),
    }


def build_cycle_anti_freeze_payload(
    *,
    raw_candidates_count: int,
    rejected_signals: list[dict[str, Any]],
    shadow_candidates_count: int = 0,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    af = cfg if cfg is not None else load_anti_freeze_config()
    if not af.get("enabled", True):
        return {}
    m = af.get("metrics") or {}
    if not m.get("include_in_cycle_summary", True):
        return {}
    br = summarize_reject_breakdown(rejected_signals, cfg=af)
    rl = reject_learning_summary(rejected_signals, cfg=af)
    return {
        "anti_freeze": {
            "raw_candidates_count": int(raw_candidates_count),
            "shadow_candidates_count": int(shadow_candidates_count),
            **br,
            "reject_learning": rl,
            "freeze_hint_high_raw_high_hard": bool(
                raw_candidates_count >= 5 and br["hard_blocked_count"] >= max(3, raw_candidates_count // 2)
            ),
        }
    }
