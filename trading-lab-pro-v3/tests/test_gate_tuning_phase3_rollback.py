import json

from core.observability import gate_tuning_store as gts
from core.observability.gate_tuning_lifecycle import APPLIED, ROLLED_BACK
import core.observability.gate_tuning_phase3_override as ov_mod
from core.observability.gate_tuning_phase3_rollback import run_rollback_once


def test_rollback_dry_run_no_store(tmp_path, monkeypatch):
    monkeypatch.setattr(gts, "_STORE_PATH", tmp_path / "s.json")
    gts.save_store(
        {
            "version": 2,
            "proposals": [
                {
                    "proposal_id": "r1",
                    "status": APPLIED,
                    "application": {"applied_at": "2026-01-01T00:00:00Z"},
                }
            ],
        }
    )
    r = run_rollback_once(proposal_id="r1", dry_run=True)
    assert r["ok"] is True
    assert gts.load_store()["proposals"][0]["status"] == APPLIED


def test_rollback_live_marks_reverted_in_override_store(tmp_path, monkeypatch):
    o_path = tmp_path / "overrides.json"
    monkeypatch.setattr(ov_mod, "_STORE_PATH", o_path)
    ref = "gtp3:ENTRY_WEAK_BODY:20260101T000000Z:abc12345"
    ov_mod.save_override_store(
        {
            "version": 1,
            "entries": [
                {
                    "override_ref": ref,
                    "gate_code": "ENTRY_WEAK_BODY",
                    "proposal_id": "r1",
                    "kind": "penalty_delta",
                    "old_penalty": -0.06,
                    "new_penalty": -0.04,
                    "applied_at": "2026-01-01T00:00:00Z",
                    "expires_at": "2099-01-01T00:00:00Z",
                    "reverted": False,
                    "paper_only": True,
                }
            ],
        }
    )

    monkeypatch.setattr(gts, "_STORE_PATH", tmp_path / "gate_tuning_store.json")
    gts.save_store(
        {
            "version": 2,
            "proposals": [
                {
                    "proposal_id": "r1",
                    "status": APPLIED,
                    "application": {
                        "applied_at": "2026-01-01T00:00:00Z",
                        "runtime_override_ref": ref,
                    },
                }
            ],
        }
    )
    monkeypatch.setattr(
        "core.observability.gate_tuning_phase3_rollback.log_decision", lambda *a, **k: None
    )

    r = run_rollback_once(proposal_id="r1", dry_run=False)
    assert r["ok"] is True
    assert r["store_updated"] is True
    assert r["runtime_revert"]["reverted"] is True
    assert gts.load_store()["proposals"][0]["status"] == ROLLED_BACK
    ent = json.loads(o_path.read_text(encoding="utf-8"))["entries"][0]
    assert ent["reverted"] is True
