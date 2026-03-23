"""
Apply runner Phase 3 — baseline thật + runtime override penalty_delta; mặc định dry-run.
Contract: docs/v9/gate_tuning_phase3_apply_runner.md
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from core.observability.decision_log import log_decision
from core.observability.gate_tuning_lifecycle import (
    APPLIED,
    PROPOSED,
    can_transition,
    proposal_effective_status,
)
from core.observability.gate_tuning_phase3_baseline import capture_baseline_snapshot_for_apply
from core.observability.gate_tuning_phase3_config import load_gate_tuning_phase3_config
from core.observability.gate_tuning_phase3_override import apply_runtime_override_for_proposal
from core.observability.gate_tuning_phase3_validate import (
    validate_baseline_at_apply,
    validate_conservative_apply_actions,
)
from core.observability.gate_tuning_store import load_store, update_proposal_by_id


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def intended_actions_from_proposal(p: dict[str, Any]) -> list[str]:
    """Map proposal_type → một action (conservative)."""
    pt = str(p.get("proposal_type") or "").lower()
    if "threshold" in pt and "penalty" not in pt:
        return ["threshold_relax"]
    return ["penalty_delta"]


def _active_applied_count(proposals: list[dict[str, Any]]) -> int:
    return sum(1 for p in proposals if proposal_effective_status(p) == APPLIED)


def select_eligible_proposal(
    proposals: list[dict[str, Any]],
    cfg: dict[str, Any],
    *,
    proposal_id: str | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """
    Trả (proposal, checks). checks: {code, ok, detail}.
    """
    checks: list[dict[str, Any]] = []
    scope = cfg.get("apply_scope") or {}
    allowed = {str(x).strip() for x in (scope.get("auto_apply_allowed_gates") or []) if str(x).strip()}
    max_conc = int(scope.get("max_concurrent_applied_tunings") or 1)

    ac = _active_applied_count(proposals)
    ok_conc = ac < max_conc
    checks.append(
        {
            "code": "max_concurrent_applied_tunings",
            "ok": ok_conc,
            "detail": f"active_applied={ac} max={max_conc}",
        }
    )
    if not ok_conc:
        return None, checks

    candidates: list[dict[str, Any]] = []
    for p in proposals:
        if proposal_effective_status(p) != PROPOSED:
            continue
        gid = str(p.get("gate_code") or "").strip()
        ok_gate = gid in allowed if allowed else False
        if not allowed:
            checks.append({"code": "auto_apply_allowed_gates", "ok": False, "detail": "empty allowlist"})
            return None, checks
        if not ok_gate:
            continue
        candidates.append(p)

    if proposal_id:
        pid = str(proposal_id).strip()
        hit = next((c for c in candidates if str(c.get("proposal_id") or "") == pid), None)
        checks.append(
            {
                "code": "proposal_id_match",
                "ok": hit is not None,
                "detail": pid,
            }
        )
        return (hit, checks) if hit else (None, checks)

    if not candidates:
        checks.append({"code": "has_proposed_eligible", "ok": False, "detail": "no matching gate"})
        return None, checks

    candidates.sort(key=lambda x: float(x.get("overblocking_score") or 0), reverse=True)
    checks.append({"code": "has_proposed_eligible", "ok": True, "detail": f"n={len(candidates)}"})
    return candidates[0], checks


def run_apply_once(
    *,
    dry_run: bool = True,
    proposal_id: str | None = None,
    db_session: Any | None = None,
    portfolio_name: str = "Paper Portfolio",
) -> dict[str, Any]:
    cfg = load_gate_tuning_phase3_config()
    enabled = bool(cfg.get("enabled"))
    errors: list[str] = []
    out: dict[str, Any] = {
        "ok": True,
        "dry_run": dry_run,
        "phase3_enabled": enabled,
        "skipped_reason": None,
        "selected_proposal_id": None,
        "eligibility": {"checks": []},
        "intended_actions": [],
        "conservative_ok": False,
        "conservative_error": "",
        "baseline_at_apply": None,
        "baseline_validation_ok": False,
        "baseline_validation_error": "",
        "runtime_override": None,
        "lifecycle_ok": False,
        "store_updated": False,
        "errors": errors,
    }

    st = load_store()
    proposals = list(st.get("proposals") or [])

    if not enabled and not dry_run:
        out["skipped_reason"] = "phase3_disabled"
        out["ok"] = True
        return out

    selected, checks = select_eligible_proposal(proposals, cfg, proposal_id=proposal_id)
    out["eligibility"]["checks"] = checks
    if selected is None:
        out["skipped_reason"] = "no_eligible_proposal"
        for c in checks:
            if c.get("code") == "max_concurrent_applied_tunings" and not c.get("ok"):
                out["skipped_reason"] = "max_concurrent_applied"
                break
        return out

    out["selected_proposal_id"] = str(selected.get("proposal_id") or "")

    actions = intended_actions_from_proposal(selected)
    out["intended_actions"] = actions
    c_ok, c_err = validate_conservative_apply_actions(actions, cfg)
    out["conservative_ok"] = c_ok
    out["conservative_error"] = c_err
    if not c_ok:
        errors.append(f"conservative: {c_err}")

    sess = db_session
    owned = False
    if sess is None:
        try:
            from core.db import SessionLocal

            sess = SessionLocal()
            owned = True
        except Exception:
            sess = None
    try:
        baseline = capture_baseline_snapshot_for_apply(
            selected,
            cfg,
            db_session=sess,
            portfolio_name=portfolio_name,
        )
    finally:
        if owned and sess is not None:
            try:
                sess.close()
            except Exception:
                pass

    out["baseline_at_apply"] = baseline
    b_ok, b_err = validate_baseline_at_apply(baseline, cfg)
    out["baseline_validation_ok"] = b_ok
    out["baseline_validation_error"] = b_err
    if not b_ok:
        errors.append(f"baseline: {b_err}")

    fr = str(proposal_effective_status(selected))
    l_ok = can_transition(fr, APPLIED)
    out["lifecycle_ok"] = l_ok
    if not l_ok:
        errors.append(f"lifecycle: cannot transition {fr} -> applied")

    ttl = int((cfg.get("apply_scope") or {}).get("default_ttl_minutes") or 90)
    applied_at = datetime.now(timezone.utc)
    expires_at = applied_at + timedelta(minutes=max(1, ttl))
    exp_iso = expires_at.strftime("%Y-%m-%dT%H:%M:%SZ")

    if dry_run:
        out["skipped_reason"] = "dry_run"
        out["runtime_override"] = {
            "dry_run": True,
            "would_apply": bool(enabled and c_ok and b_ok and l_ok),
            "would_intended_action": actions[0] if actions else None,
            "would_ttl_minutes": ttl,
            "note": "Dry-run: no override file write",
        }
        if not enabled:
            out["note"] = "phase3.enabled=false — chỉ inspect; live sẽ không ghi store."
        return out

    if not enabled:
        out["skipped_reason"] = "phase3_disabled"
        return out

    if not (c_ok and b_ok and l_ok):
        out["ok"] = False
        out["skipped_reason"] = "validation_failed"
        return out

    intended = str(actions[0]).strip() if actions else "penalty_delta"
    ov = apply_runtime_override_for_proposal(selected, cfg, intended_action=intended)
    out["runtime_override"] = ov
    if not ov.get("ok"):
        out["ok"] = False
        out["skipped_reason"] = "runtime_override_failed"
        errors.append(f"override: {ov.get('error') or 'unknown'}")
        return out

    ref = str(ov.get("override_ref") or "")
    exp_applied = str(ov.get("expires_at") or exp_iso)

    patch = {
        "status": APPLIED,
        "application": {
            "applied_at": _utc_iso(),
            "expires_at": exp_applied,
            "ttl_minutes": ttl,
            "runtime_override_ref": ref,
            "runtime_override_store": ov.get("store"),
            "scope": {
                "execution_mode": "paper",
                "gate_code": str(selected.get("gate_code") or ""),
            },
            "action_types": actions,
        },
        "baseline_at_apply": baseline,
    }
    pid = str(selected.get("proposal_id") or "")
    updated, uerr = update_proposal_by_id(pid, patch)
    if not updated:
        out["ok"] = False
        errors.append(uerr)
        out["skipped_reason"] = "store_update_failed"
        return out

    out["store_updated"] = True
    log_decision(
        "gate_tuning_applied",
        {
            "proposal_id": pid,
            "gate_code": str(selected.get("gate_code") or ""),
            "override_ref": ref,
            "intended_actions": actions,
            "expires_at": exp_applied,
        },
    )
    return out
