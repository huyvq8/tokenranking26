"""
Resolve shadow_candidate rows after a delay: log shadow_outcome with price drift vs entry.
Gated by anti_freeze.shadow_mode.followup_enabled (default off).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
_LOG_PATH = _ROOT / "data" / "decision_log.jsonl"
_STATE_PATH = _ROOT / "storage" / "shadow_followup_state.json"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(ts: str | None) -> datetime | None:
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


def _load_state() -> dict[str, Any]:
    if not _STATE_PATH.exists():
        return {"processed_keys": []}
    try:
        raw = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {"processed_keys": []}
    except Exception:
        return {"processed_keys": []}


def _save_state(st: dict[str, Any]) -> None:
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    keys = st.get("processed_keys") or []
    if isinstance(keys, list) and len(keys) > 2500:
        st = {**st, "processed_keys": keys[-2000:]}
    _STATE_PATH.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")


def process_pending_shadow_outcomes(
    *,
    quotes: dict[str, Any],
    min_age_minutes: float = 15.0,
    max_age_hours: float = 6.0,
) -> int:
    from core.observability.anti_freeze_metrics import load_anti_freeze_config

    cfg = load_anti_freeze_config()
    sm = cfg.get("shadow_mode") or {}
    if not cfg.get("enabled", True) or not sm.get("enabled") or not sm.get("followup_enabled"):
        return 0
    if not _LOG_PATH.exists():
        return 0
    try:
        raw = _LOG_PATH.read_text(encoding="utf-8")
    except Exception:
        return 0
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()][-800:]
    now = _utcnow()
    st = _load_state()
    done = {str(x) for x in (st.get("processed_keys") or []) if x}
    logged = 0
    try:
        from core.observability.decision_log import log_decision
    except Exception:
        return 0

    for ln in lines:
        try:
            row = json.loads(ln)
        except Exception:
            continue
        if str(row.get("event") or "") != "shadow_candidate":
            continue
        ts = str(row.get("ts") or "")
        sym = str(row.get("symbol") or "").strip().upper()
        strat = str(row.get("strategy_name") or "").strip()
        key = f"{ts}|{sym}|{strat}"
        if key in done:
            continue
        dt = _parse_ts(ts)
        if dt is None:
            continue
        age = now - dt
        if age < timedelta(minutes=max(1.0, float(min_age_minutes))):
            continue
        if age > timedelta(hours=max(0.5, float(max_age_hours))):
            done.add(key)
            continue
        pl = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        entry = pl.get("entry_price")
        try:
            ep = float(entry) if entry is not None else None
        except (TypeError, ValueError):
            ep = None
        if ep is None or ep <= 0 or not sym:
            done.add(key)
            continue
        q = quotes.get(sym)
        px = float(getattr(q, "price", q)) if q is not None else None
        if px is None or px <= 0:
            continue
        side = str(pl.get("side") or "").lower()
        drift = (px - ep) / ep if ep else 0.0
        if side == "short":
            drift = -drift
        try:
            log_decision(
                "shadow_outcome",
                {
                    "entry_price": ep,
                    "price_now": px,
                    "drift_signed_vs_side": round(float(drift), 6),
                    "followup_after_minutes": round(age.total_seconds() / 60.0, 2),
                    "source_ts": ts,
                },
                symbol=sym,
                strategy_name=strat,
                reason_code="SHADOW_OUTCOME",
            )
            logged += 1
        except Exception:
            pass
        done.add(key)

    st["processed_keys"] = list(done)[-2000:]
    _save_state(st)
    return logged
