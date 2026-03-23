"""Phase 3 runtime override store: apply + revert (isolated store path)."""
from __future__ import annotations

import json

import pytest

import core.observability.gate_tuning_phase3_override as ov


@pytest.fixture
def iso_store(tmp_path, monkeypatch):
    p = tmp_path / "gate_tuning_phase3_overrides.json"
    monkeypatch.setattr(ov, "_STORE_PATH", p)
    return p


def test_apply_then_revert_penalty_delta(iso_store, monkeypatch):
    monkeypatch.setattr(ov, "has_active_override_for_gate", lambda gate, now=None: False)
    proposal = {
        "proposal_id": "p-test",
        "gate_code": "ENTRY_WEAK_BODY",
        "proposal_type": "recommend_penalty_or_threshold",
    }
    cfg = {"apply_scope": {"default_ttl_minutes": 60}}
    r = ov.apply_runtime_override_for_proposal(proposal, cfg, intended_action="penalty_delta")
    assert r["ok"] is True
    assert r["override_ref"].startswith("gtp3:ENTRY_WEAK_BODY:")
    data = json.loads(iso_store.read_text(encoding="utf-8"))
    assert len(data["entries"]) == 1
    assert data["entries"][0]["new_penalty"] != data["entries"][0]["old_penalty"]

    rev = ov.revert_runtime_override(r["override_ref"], proposal=proposal)
    assert rev["reverted"] is True
    data2 = json.loads(iso_store.read_text(encoding="utf-8"))
    assert data2["entries"][0]["reverted"] is True


def test_apply_rejects_second_active_same_gate(iso_store):
    proposal = {
        "proposal_id": "p1",
        "gate_code": "ENTRY_WEAK_BODY",
        "proposal_type": "recommend_penalty_or_threshold",
    }
    cfg = {"apply_scope": {"default_ttl_minutes": 60}}
    r1 = ov.apply_runtime_override_for_proposal(proposal, cfg, intended_action="penalty_delta")
    assert r1["ok"] is True
    r2 = ov.apply_runtime_override_for_proposal(
        {**proposal, "proposal_id": "p2"}, cfg, intended_action="penalty_delta"
    )
    assert r2["ok"] is False
    assert "active_override" in r2["error"]
