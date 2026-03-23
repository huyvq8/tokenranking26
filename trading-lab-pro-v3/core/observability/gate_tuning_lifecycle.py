"""
Trạng thái lifecycle + chuyển trạng thái cho gate tuning (Phase 3 prep).
Dashboard / script / engine đọc status qua proposal_effective_status + can_transition (single source).
Spec: docs/v9/gate_tuning_phase_3_prep.md
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

# A. TTL lifecycle — docs/v9/gate_tuning_phase_3_prep.md
PROPOSED = "proposed"
APPLIED = "applied"
EXPIRED = "expired"
ROLLED_BACK = "rolled_back"
CONFIRMED_GOOD = "confirmed_good"
CONFIRMED_BAD = "confirmed_bad"

PROPOSAL_STATUSES: tuple[str, ...] = (
    PROPOSED,
    APPLIED,
    EXPIRED,
    ROLLED_BACK,
    CONFIRMED_GOOD,
    CONFIRMED_BAD,
)

TERMINAL_STATUSES: frozenset[str] = frozenset(
    {EXPIRED, ROLLED_BACK, CONFIRMED_GOOD, CONFIRMED_BAD}
)

_VALID_NEXT: dict[str, frozenset[str]] = {
    PROPOSED: frozenset({APPLIED}),
    APPLIED: frozenset({EXPIRED, ROLLED_BACK, CONFIRMED_GOOD, CONFIRMED_BAD}),
    EXPIRED: frozenset(),
    ROLLED_BACK: frozenset(),
    CONFIRMED_GOOD: frozenset(),
    CONFIRMED_BAD: frozenset(),
}


def is_valid_status(s: str | None) -> bool:
    return isinstance(s, str) and s in PROPOSAL_STATUSES


def is_terminal_status(s: str | None) -> bool:
    return isinstance(s, str) and s in TERMINAL_STATUSES


def can_transition(from_status: str | None, to_status: str) -> bool:
    fr = from_status or PROPOSED
    if not is_valid_status(fr) or not is_valid_status(to_status):
        return False
    return to_status in _VALID_NEXT.get(fr, frozenset())


def default_new_proposal_fields() -> dict[str, Any]:
    """Field mặc định khi append proposal (Phase 3-ready)."""
    return {
        "status": PROPOSED,
        "application": None,
        "baseline_at_apply": None,
        "outcome_review": None,
    }


def merge_proposal_defaults(row: dict[str, Any]) -> dict[str, Any]:
    base = default_new_proposal_fields()
    out = {**base, **row}
    if not is_valid_status(out.get("status")):
        out["status"] = PROPOSED
    return out


def parse_utc_iso(s: str | None) -> datetime | None:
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


def proposal_effective_status(row: dict[str, Any] | None) -> str:
    """Nguồn thật: chỉ `status` trên record; không suy từ application/outcome_review."""
    if not row:
        return PROPOSED
    st = row.get("status")
    if is_valid_status(st):
        return str(st)
    return PROPOSED


def outcome_review_completed(row: dict[str, Any]) -> bool:
    rev = row.get("outcome_review")
    if not isinstance(rev, dict):
        return False
    return bool(rev.get("completed") is True or rev.get("final"))


def is_pending_review(
    row: dict[str, Any],
    *,
    now_utc: datetime | None = None,
    min_review_minutes_after_apply: float = 45.0,
) -> bool:
    """applied + đủ phút review + chưa hoàn tất outcome_review."""
    if proposal_effective_status(row) != APPLIED:
        return False
    now = now_utc or datetime.now(timezone.utc)
    app = row.get("application")
    if not isinstance(app, dict):
        return False
    applied_at = parse_utc_iso(str(app.get("applied_at") or ""))
    if applied_at is None:
        return False
    elapsed_m = (now - applied_at).total_seconds() / 60.0
    if elapsed_m < float(min_review_minutes_after_apply):
        return False
    return not outcome_review_completed(row)


def ops_summary_from_proposals(
    proposals: list[dict[str, Any]],
    *,
    now_utc: datetime | None = None,
    min_review_minutes_after_apply: float = 45.0,
    recent_limit: int = 10,
) -> dict[str, Any]:
    """
    Ops view: active applies, pending review, rolled_back / confirmed_good gần đây.
    Sắp xếp recent theo stored_at | created_at (string ISO, lex desc gần đúng nếu cùng format).
    """
    now = now_utc or datetime.now(timezone.utc)

    def _sort_key(p: dict[str, Any]) -> str:
        return str(p.get("stored_at") or p.get("created_at") or p.get("proposal_id") or "")

    active = [p for p in proposals if proposal_effective_status(p) == APPLIED]
    pending = [
        p
        for p in proposals
        if is_pending_review(
            p,
            now_utc=now,
            min_review_minutes_after_apply=min_review_minutes_after_apply,
        )
    ]
    rolled = [p for p in proposals if proposal_effective_status(p) == ROLLED_BACK]
    good = [p for p in proposals if proposal_effective_status(p) == CONFIRMED_GOOD]
    rolled.sort(key=_sort_key, reverse=True)
    good.sort(key=_sort_key, reverse=True)
    return {
        "active_applies": active,
        "pending_review": pending,
        "recent_rolled_back": rolled[:recent_limit],
        "recent_confirmed_good": good[:recent_limit],
        "counts": {
            "active_applies": len(active),
            "pending_review": len(pending),
            "rolled_back_total": len(rolled),
            "confirmed_good_total": len(good),
        },
    }
