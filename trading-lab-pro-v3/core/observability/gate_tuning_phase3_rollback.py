"""
Rollback Phase 3 — applied -> rolled_back; revert runtime override + decision log.
Spec: docs/v9/gate_tuning_phase_3_baseline_and_override.md
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.observability.decision_log import log_decision
from core.observability.gate_tuning_lifecycle import (
    APPLIED,
    ROLLED_BACK,
    can_transition,
    proposal_effective_status,
)
from core.observability.gate_tuning_phase3_override import revert_runtime_override
from core.observability.gate_tuning_store import load_store, update_proposal_by_id


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_rollback_once(
    *,
    proposal_id: str,
    dry_run: bool = True,
    reason: str = "",
) -> dict[str, Any]:
    pid = str(proposal_id or "").strip()
    out: dict[str, Any] = {
        "ok": False,
        "dry_run": dry_run,
        "proposal_id": pid,
        "reason": reason,
        "previous_status": None,
        "lifecycle_ok": False,
        "store_updated": False,
        "runtime_revert": {"reverted": False, "note": "dry_run"},
        "errors": [],
    }
    if not pid:
        out["errors"].append("empty_proposal_id")
        return out

    st = load_store()
    hit = next(
        (p for p in (st.get("proposals") or []) if str(p.get("proposal_id") or "").strip() == pid),
        None,
    )
    if not hit:
        out["errors"].append("proposal_id_not_found")
        return out

    prev = proposal_effective_status(hit)
    out["previous_status"] = prev
    if prev != APPLIED:
        out["errors"].append(f"expected_status_applied got {prev}")
        return out

    l_ok = can_transition(prev, ROLLED_BACK)
    out["lifecycle_ok"] = l_ok
    if not l_ok:
        out["errors"].append("cannot_transition_to_rolled_back")
        return out

    out["ok"] = True
    app = hit.get("application") if isinstance(hit.get("application"), dict) else {}
    override_ref = str(app.get("runtime_override_ref") or "").strip()

    if dry_run:
        out["runtime_revert"] = {
            "dry_run": True,
            "override_ref": override_ref or None,
            "note": "Dry-run: no override revert",
        }
        return out

    rev = revert_runtime_override(override_ref, proposal=hit)
    out["runtime_revert"] = rev

    patch = {
        "status": ROLLED_BACK,
        "application": {
            **app,
            "rolled_back_at": _utc_iso(),
            "rollback_reason": reason or "rollback_runner",
        },
    }
    ok, err = update_proposal_by_id(pid, patch)
    if not ok:
        out["ok"] = False
        out["errors"].append(err)
        return out
    out["store_updated"] = True
    log_decision(
        "gate_tuning_rollback",
        {
            "proposal_id": pid,
            "override_ref": override_ref or None,
            "runtime_revert": rev,
            "reason": reason or "rollback_runner",
        },
    )
    return out
