"""
Review runner Phase 3 — skeleton: quét applied, báo cáo TTL / pending review, không ghi store khi dry-run.
Sau này: delta outcome, confirmed_*, expired. Spec: gate_tuning_phase_3_prep.md § F
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.observability.gate_tuning_lifecycle import (
    APPLIED,
    parse_utc_iso,
    proposal_effective_status,
    is_pending_review,
)
from core.observability.gate_tuning_phase3_config import load_gate_tuning_phase3_config
from core.observability.gate_tuning_store import load_store


def run_review_once(
    *,
    dry_run: bool = True,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    now = now_utc or datetime.now(timezone.utc)
    cfg = load_gate_tuning_phase3_config()
    rr = cfg.get("rollback_rules") or {}
    min_rev = float(rr.get("min_review_minutes_after_apply", 45))

    st = load_store()
    proposals = list(st.get("proposals") or [])
    applied = [p for p in proposals if proposal_effective_status(p) == APPLIED]

    would_expire: list[dict[str, Any]] = []
    would_pending: list[dict[str, Any]] = []
    for p in applied:
        pid = str(p.get("proposal_id") or "")
        app = p.get("application") if isinstance(p.get("application"), dict) else {}
        exp = parse_utc_iso(str(app.get("expires_at") or ""))
        if exp is not None and now >= exp:
            would_expire.append({"proposal_id": pid, "reason": "ttl_reached"})
        if is_pending_review(p, now_utc=now, min_review_minutes_after_apply=min_rev):
            would_pending.append(
                {
                    "proposal_id": pid,
                    "reason": "pending_outcome_review",
                }
            )

    out = {
        "ok": True,
        "dry_run": dry_run,
        "phase3_enabled": bool(cfg.get("enabled")),
        "applied_count": len(applied),
        "would_mark_expired": would_expire,
        "would_pending_review": would_pending,
        "store_mutations": [],
        "note": "Skeleton — chưa chuyển expired/confirmed_*; chỉ báo cáo.",
    }

    if dry_run:
        return out

    # Live mutations deferred — tránh đổi status khi chưa có delta logic.
    out["note"] = "Live store updates not implemented; use dry_run until review logic lands."
    return out
