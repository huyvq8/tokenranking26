from core.observability.gate_tuning_lifecycle import (
    APPLIED,
    CONFIRMED_BAD,
    EXPIRED,
    PROPOSED,
    ROLLED_BACK,
    can_transition,
    default_new_proposal_fields,
    is_terminal_status,
    merge_proposal_defaults,
)


def test_default_new_proposal_fields():
    d = default_new_proposal_fields()
    assert d["status"] == PROPOSED
    assert d["application"] is None
    assert d["baseline_at_apply"] is None
    assert d["outcome_review"] is None


def test_merge_preserves_explicit_status():
    m = merge_proposal_defaults({"gate_code": "X", "status": APPLIED})
    assert m["status"] == APPLIED
    assert m["gate_code"] == "X"


def test_merge_invalid_status_reset():
    m = merge_proposal_defaults({"status": "nope"})
    assert m["status"] == PROPOSED


def test_transitions():
    assert can_transition(PROPOSED, APPLIED)
    assert not can_transition(PROPOSED, EXPIRED)
    assert can_transition(APPLIED, ROLLED_BACK)
    assert can_transition(APPLIED, EXPIRED)
    assert can_transition(APPLIED, CONFIRMED_BAD)
    assert not can_transition(EXPIRED, APPLIED)


def test_terminal():
    assert is_terminal_status(EXPIRED)
    assert not is_terminal_status(APPLIED)
