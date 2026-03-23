"""Lưu proposal tuning; Phase 3 prep: status lifecycle (xem gate_tuning_lifecycle)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.observability.gate_tuning_lifecycle import merge_proposal_defaults

_ROOT = Path(__file__).resolve().parent.parent.parent
_STORE_PATH = _ROOT / "storage" / "gate_tuning_store.json"


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_store() -> dict[str, Any]:
    if not _STORE_PATH.exists():
        return {"version": 2, "proposals": []}
    try:
        raw = json.loads(_STORE_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {"version": 2, "proposals": []}
        raw.setdefault("version", 2)
        raw.setdefault("proposals", [])
        return raw
    except Exception:
        return {"version": 2, "proposals": []}


def save_store(data: dict[str, Any]) -> None:
    _STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    props = data.get("proposals") or []
    if isinstance(props, list) and len(props) > 80:
        data = {**data, "proposals": props[-80:]}
    _STORE_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def update_proposal_by_id(proposal_id: str, patch: dict[str, Any]) -> tuple[bool, str]:
    """Merge `patch` vào proposal trùng `proposal_id`."""
    pid = str(proposal_id or "").strip()
    if not pid:
        return False, "empty_proposal_id"
    st = load_store()
    props = list(st.get("proposals") or [])
    for i, p in enumerate(props):
        if str(p.get("proposal_id") or "").strip() == pid:
            merged = merge_proposal_defaults({**p, **patch})
            merged["stored_at"] = _utc_iso()
            props[i] = merged
            st["proposals"] = props
            save_store(st)
            return True, ""
    return False, "proposal_id_not_found"


def append_proposals(new_items: list[dict[str, Any]]) -> dict[str, Any]:
    st = load_store()
    props = list(st.get("proposals") or [])
    for p in new_items:
        ts = _utc_iso()
        row = merge_proposal_defaults(dict(p))
        row["stored_at"] = ts
        if not row.get("created_at"):
            row["created_at"] = ts
        props.append(row)
    st["proposals"] = props
    save_store(st)
    return st
