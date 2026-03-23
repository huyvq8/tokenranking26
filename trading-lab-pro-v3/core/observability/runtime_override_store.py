"""
TTL runtime overrides (anti-freeze watchdog) — không sửa config gốc.
Giữ `persistent` (watchdog stage) khi TTL hết hạn.
Spec: docs/v9/anti_freeze_adaptive_execution.md §8.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
_STORE_PATH = _ROOT / "storage" / "anti_freeze_overrides.json"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _default_store() -> dict[str, Any]:
    return {
        "version": 2,
        "relaxed_min_signal_score": None,
        "expires_at": None,
        "reason": "",
        "meta": {},
        "persistent": {"watchdog_last_stage": 0},
        "exploration_force_expires_at": None,
        "exploration_size_mult": None,
    }


def load_store() -> dict[str, Any]:
    if not _STORE_PATH.exists():
        return _default_store()
    try:
        raw = json.loads(_STORE_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _default_store()
        base = _default_store()
        base.update(raw)
        base.setdefault("persistent", {"watchdog_last_stage": 0})
        base["persistent"].setdefault("watchdog_last_stage", 0)
        return base
    except Exception:
        return _default_store()


def save_store(data: dict[str, Any]) -> None:
    _STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    _STORE_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _parse_expiry(s: str | None) -> datetime | None:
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


def clear_expired_overrides() -> dict[str, Any]:
    st = load_store()
    now = _utcnow()
    changed = False
    exp = _parse_expiry(st.get("expires_at"))
    if exp is not None and now >= exp:
        st["relaxed_min_signal_score"] = None
        st["expires_at"] = None
        st["reason"] = ""
        changed = True
    ex_exp = _parse_expiry(st.get("exploration_force_expires_at"))
    if ex_exp is not None and now >= ex_exp:
        st["exploration_force_expires_at"] = None
        st["exploration_size_mult"] = None
        changed = True
    if changed:
        save_store(st)
    return st


def get_active_relaxed_min_signal_score() -> float | None:
    st = clear_expired_overrides()
    v = st.get("relaxed_min_signal_score")
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def get_exploration_size_mult() -> float | None:
    st = clear_expired_overrides()
    if st.get("exploration_force_expires_at") is None:
        return None
    v = st.get("exploration_size_mult")
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def get_watchdog_last_stage() -> int:
    st = clear_expired_overrides()
    try:
        return int((st.get("persistent") or {}).get("watchdog_last_stage") or 0)
    except (TypeError, ValueError):
        return 0


def _merge_save(**updates: Any) -> dict[str, Any]:
    st = clear_expired_overrides()
    for k, v in updates.items():
        if k == "meta" and isinstance(v, dict):
            st["meta"] = {**(st.get("meta") or {}), **v}
        elif k == "persistent" and isinstance(v, dict):
            st["persistent"] = {**(st.get("persistent") or {}), **v}
        else:
            st[k] = v
    save_store(st)
    return st


def apply_relaxed_min_signal_score(
    value: float,
    *,
    ttl_minutes: int,
    reason: str,
    meta: dict[str, Any] | None = None,
    exploration_mult: float | None = None,
    exploration_ttl_minutes: int | None = None,
    persistent_updates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    exp = _utcnow() + timedelta(minutes=max(1, int(ttl_minutes)))
    upd: dict[str, Any] = {
        "relaxed_min_signal_score": round(float(value), 4),
        "expires_at": exp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reason": str(reason or "")[:200],
        "meta": {**(meta or {})},
    }
    if exploration_mult is not None and exploration_ttl_minutes is not None:
        ex = _utcnow() + timedelta(minutes=max(1, int(exploration_ttl_minutes)))
        upd["exploration_size_mult"] = max(0.05, float(exploration_mult))
        upd["exploration_force_expires_at"] = ex.strftime("%Y-%m-%dT%H:%M:%SZ")
    if persistent_updates:
        st0 = clear_expired_overrides()
        upd["persistent"] = {**(st0.get("persistent") or {}), **persistent_updates}
    return _merge_save(**upd)


def apply_min_signal_relaxation_pct(
    reference_min: float,
    *,
    relax_pct: float,
    floor: float,
    ttl_minutes: int,
    reason: str,
    meta: dict[str, Any] | None = None,
    exploration_mult: float | None = None,
    exploration_ttl_minutes: int | None = None,
    persistent_updates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ref = max(0.01, float(reference_min))
    pct = max(0.0, float(relax_pct))
    target = ref * (1.0 - pct / 100.0)
    target = max(float(floor), min(ref, target))
    return apply_relaxed_min_signal_score(
        target,
        ttl_minutes=ttl_minutes,
        reason=reason,
        meta={**(meta or {}), "reference_min": ref, "relax_pct": pct, "floor": floor},
        exploration_mult=exploration_mult,
        exploration_ttl_minutes=exploration_ttl_minutes,
        persistent_updates=persistent_updates,
    )
