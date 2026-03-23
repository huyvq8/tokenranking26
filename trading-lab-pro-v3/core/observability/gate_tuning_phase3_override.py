"""
Runtime override Phase 3 — penalty_delta TTL; apply/revert; không sửa config repo.
Spec: docs/v9/gate_tuning_phase_3_baseline_and_override.md §7–9
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core.observability.anti_freeze_metrics import load_anti_freeze_config
from core.observability.penalty_engine import load_penalty_engine_config, resolve_gate_mode_and_penalty_core

_ROOT = Path(__file__).resolve().parent.parent.parent
_STORE_PATH = _ROOT / "storage" / "gate_tuning_phase3_overrides.json"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(s: str | None) -> datetime | None:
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


def _default_store() -> dict[str, Any]:
    return {"version": 1, "entries": []}


def load_override_store() -> dict[str, Any]:
    if not _STORE_PATH.exists():
        return _default_store()
    try:
        raw = json.loads(_STORE_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _default_store()
        raw.setdefault("version", 1)
        raw.setdefault("entries", [])
        if not isinstance(raw["entries"], list):
            raw["entries"] = []
        return raw
    except Exception:
        return _default_store()


def save_override_store(data: dict[str, Any]) -> None:
    _STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    entries = data.get("entries") or []
    if isinstance(entries, list) and len(entries) > 200:
        data = {**data, "entries": entries[-200:]}
    _STORE_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _iter_active_entries(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or _utcnow()
    out: list[dict[str, Any]] = []
    for e in load_override_store().get("entries") or []:
        if not isinstance(e, dict):
            continue
        if e.get("reverted"):
            continue
        exp = _parse_iso(str(e.get("expires_at") or ""))
        if exp is not None and now >= exp:
            continue
        out.append(e)
    return out


def active_penalty_override_for_gate(gate_code: str, now: datetime | None = None) -> float | None:
    """Penalty hiệu lực từ override active (kind penalty_delta)."""
    g = str(gate_code or "").strip()
    if not g:
        return None
    now = now or _utcnow()
    for e in _iter_active_entries(now):
        if str(e.get("gate_code") or "") != g:
            continue
        if str(e.get("kind") or "") != "penalty_delta":
            continue
        try:
            return float(e.get("new_penalty"))
        except (TypeError, ValueError):
            return None
    return None


def has_active_override_for_gate(gate_code: str, now: datetime | None = None) -> bool:
    g = str(gate_code or "").strip()
    for e in _iter_active_entries(now):
        if str(e.get("gate_code") or "") == g:
            return True
    return False


def apply_runtime_override_for_proposal(
    proposal: dict[str, Any],
    cfg: dict[str, Any],
    *,
    now_utc: datetime | None = None,
    intended_action: str = "penalty_delta",
) -> dict[str, Any]:
    """
    Chỉ penalty_delta (giảm độ âm penalty) được hỗ trợ đầy đủ; threshold_relax → lỗi rõ.
    """
    now = now_utc or _utcnow()
    gate = str(proposal.get("gate_code") or "").strip()
    pid = str(proposal.get("proposal_id") or "").strip()
    ttl = int((cfg.get("apply_scope") or {}).get("default_ttl_minutes") or 90)
    expires = now + timedelta(minutes=max(1, ttl))

    base_err: dict[str, Any] = {
        "override_ref": None,
        "store": "storage/gate_tuning_phase3_overrides.json",
        "applied_at": _iso(now),
        "expires_at": _iso(expires),
        "override_payload": {},
        "ok": False,
        "error": "",
    }

    if intended_action != "penalty_delta":
        base_err["error"] = f"unsupported_action:{intended_action}"
        return base_err

    if has_active_override_for_gate(gate, now):
        base_err["error"] = "active_override_already_exists_for_gate"
        return base_err

    af = load_anti_freeze_config()
    pe = load_penalty_engine_config(af)
    mode, old_pen = resolve_gate_mode_and_penalty_core(gate, pe)
    if mode != "soft":
        base_err["error"] = f"gate_not_soft_mode:{mode}"
        return base_err

    step = 0.02
    if old_pen < 0:
        new_pen = min(0.0, float(old_pen) + step)
    else:
        new_pen = max(0.0, float(old_pen) - step)

    suffix = uuid.uuid4().hex[:8]
    ref = f"gtp3:{gate}:{now.strftime('%Y%m%dT%H%M%SZ')}:{suffix}"

    entry = {
        "override_ref": ref,
        "gate_code": gate,
        "proposal_id": pid,
        "kind": "penalty_delta",
        "old_penalty": round(float(old_pen), 6),
        "new_penalty": round(float(new_pen), 6),
        "applied_at": _iso(now),
        "expires_at": _iso(expires),
        "reverted": False,
        "paper_only": True,
    }

    st = load_override_store()
    entries = list(st.get("entries") or [])
    entries.append(entry)
    st["entries"] = entries
    save_override_store(st)

    return {
        "override_ref": ref,
        "store": "storage/gate_tuning_phase3_overrides.json",
        "applied_at": entry["applied_at"],
        "expires_at": entry["expires_at"],
        "override_payload": {
            "gate_code": gate,
            "proposal_id": pid,
            "proposal_type": str(proposal.get("proposal_type") or ""),
            "kind": "penalty_delta",
            "old_value": entry["old_penalty"],
            "new_value": entry["new_penalty"],
            "paper_only": True,
        },
        "ok": True,
        "error": "",
    }


def revert_runtime_override(
    override_ref: str,
    proposal: dict[str, Any] | None = None,
    *,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    _ = proposal
    now = now_utc or _utcnow()
    ref = str(override_ref or "").strip()
    out = {
        "override_ref": ref,
        "reverted": False,
        "reverted_at": _iso(now),
        "note": None,
        "override_already_expired_before_revert": False,
    }
    if not ref:
        out["note"] = "empty_override_ref"
        return out

    st = load_override_store()
    entries = list(st.get("entries") or [])
    hit = None
    for i, e in enumerate(entries):
        if isinstance(e, dict) and str(e.get("override_ref") or "") == ref:
            hit = i
            break
    if hit is None:
        out["note"] = "override_ref_not_found"
        return out

    ent = entries[hit]
    exp = _parse_iso(str(ent.get("expires_at") or ""))
    if exp is not None and now >= exp:
        out["override_already_expired_before_revert"] = True

    if ent.get("reverted"):
        out["reverted"] = True
        out["note"] = "idempotent_already_reverted"
        return out

    ent["reverted"] = True
    ent["reverted_at"] = _iso(now)
    entries[hit] = ent
    st["entries"] = entries
    save_override_store(st)
    out["reverted"] = True
    return out
