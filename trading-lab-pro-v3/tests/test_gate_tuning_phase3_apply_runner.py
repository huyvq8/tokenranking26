from core.observability import gate_tuning_store as gts
from core.observability.gate_tuning_lifecycle import APPLIED, PROPOSED
from core.observability.gate_tuning_phase3_apply_runner import (
    run_apply_once,
    select_eligible_proposal,
    intended_actions_from_proposal,
)


def test_intended_actions_single():
    assert len(intended_actions_from_proposal({"proposal_type": "recommend_penalty_or_threshold"})) == 1


def test_select_eligible_best_score():
    cfg = {
        "apply_scope": {
            "auto_apply_allowed_gates": ["ENTRY_WEAK_BODY"],
            "max_concurrent_applied_tunings": 1,
        }
    }
    props = [
        {"proposal_id": "a", "status": PROPOSED, "gate_code": "ENTRY_WEAK_BODY", "overblocking_score": 0.2},
        {"proposal_id": "b", "status": PROPOSED, "gate_code": "ENTRY_WEAK_BODY", "overblocking_score": 0.9},
    ]
    sel, checks = select_eligible_proposal(props, cfg)
    assert sel and sel["proposal_id"] == "b"
    assert all(c.get("ok") for c in checks if c.get("code") == "max_concurrent_applied_tunings")


def test_select_blocked_by_concurrent():
    cfg = {
        "apply_scope": {
            "auto_apply_allowed_gates": ["G"],
            "max_concurrent_applied_tunings": 1,
        }
    }
    props = [
        {"proposal_id": "x", "status": APPLIED, "gate_code": "G"},
        {"proposal_id": "y", "status": PROPOSED, "gate_code": "G", "overblocking_score": 1.0},
    ]
    sel, _ = select_eligible_proposal(props, cfg)
    assert sel is None


def test_apply_dry_run_never_updates_store(tmp_path, monkeypatch):
    monkeypatch.setattr(gts, "_STORE_PATH", tmp_path / "gate_tuning_store.json")
    gts.save_store(
        {
            "version": 2,
            "proposals": [
                {
                    "proposal_id": "p1",
                    "status": PROPOSED,
                    "gate_code": "ENTRY_WEAK_BODY",
                    "overblocking_score": 0.5,
                    "proposal_type": "recommend_penalty_or_threshold",
                }
            ],
        }
    )
    r = run_apply_once(dry_run=True)
    assert r["store_updated"] is False
    st = gts.load_store()
    assert st["proposals"][0]["status"] == PROPOSED


def test_apply_live_updates_when_baseline_mocked(tmp_path, monkeypatch):
    import core.observability.gate_tuning_phase3_apply_runner as ar
    import core.observability.gate_tuning_phase3_config as c3cfg

    monkeypatch.setattr(gts, "_STORE_PATH", tmp_path / "gate_tuning_store.json")
    gts.save_store(
        {
            "version": 2,
            "proposals": [
                {
                    "proposal_id": "p1",
                    "status": PROPOSED,
                    "gate_code": "ENTRY_WEAK_BODY",
                    "overblocking_score": 0.5,
                    "proposal_type": "recommend_penalty_or_threshold",
                }
            ],
        }
    )

    def _cfg() -> dict:
        c = c3cfg.load_gate_tuning_phase3_config()
        return {**c, "enabled": True}

    monkeypatch.setattr(ar, "load_gate_tuning_phase3_config", _cfg)
    monkeypatch.setattr(
        ar,
        "capture_baseline_snapshot_for_apply",
        lambda *a, **kw: {
            "captured_at": "2026-01-01T00:00:00Z",
            "baseline_window_hours": 168.0,
            "portfolio": "Paper Portfolio",
            "missing_metrics": [],
            "metrics": {
                "raw_candidates_avg": 1.0,
                "signals_fired_avg": 0.5,
                "opened_avg": 0.1,
                "soft_blocked_avg": 0.2,
                "hard_blocked_avg": 0.0,
                "fast_stopout_rate": 0.05,
                "avg_realized_r": 0.1,
                "avg_pnl_per_trade": 0.5,
                "close_trade_count": 12,
            },
        },
    )
    monkeypatch.setattr(
        ar,
        "apply_runtime_override_for_proposal",
        lambda proposal, cfg, intended_action="penalty_delta", **kw: {
            "ok": True,
            "override_ref": "gtp3:ENTRY_WEAK_BODY:20260101T000000Z:deadbeef",
            "store": "storage/gate_tuning_phase3_overrides.json",
            "applied_at": "2026-01-01T00:00:00Z",
            "expires_at": "2026-01-01T01:30:00Z",
            "override_payload": {},
            "error": "",
        },
    )

    r = run_apply_once(dry_run=False)
    assert r["store_updated"] is True
    st = gts.load_store()
    assert st["proposals"][0]["status"] == APPLIED
    app = st["proposals"][0].get("application")
    assert isinstance(app, dict)
    assert app.get("runtime_override_ref", "").startswith("gtp3:")
