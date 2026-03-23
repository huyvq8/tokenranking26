from __future__ import annotations

from datetime import datetime, timezone

from core.observability.gate_code_registry import CONTEXT_GATE_REASON_CODES
from core.observability.gate_penalty_coverage import collect_gate_codes_seen


def test_collect_gate_codes_seen():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [
        {"ts": now, "event": "entry_rejected", "reason_code": "CONTEXT_GATE_EXTENSION_SCORE"},
        {"ts": now, "event": "entry_gate_soft_fail", "reason_code": "ENTRY_WEAK_BODY"},
        {"ts": now, "event": "entry_rejected", "reason_code": "VOLATILITY_GUARD_BLOCK"},
    ]
    c = collect_gate_codes_seen(rows, since=None)
    assert c["CONTEXT_GATE_EXTENSION_SCORE"] == 1
    assert c["ENTRY_WEAK_BODY"] == 1
    assert "VOLATILITY_GUARD_BLOCK" not in c


def test_registry_lists_context_codes():
    assert "CONTEXT_GATE_EXTENSION_SCORE" in CONTEXT_GATE_REASON_CODES
    assert "CONTEXT_GATE_STRUCTURE_BREAK" in CONTEXT_GATE_REASON_CODES


def test_build_report_mapped_vs_seen(monkeypatch):
    from core.observability import gate_penalty_coverage as mod

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fake_rows = [
        {"ts": now, "event": "entry_rejected", "reason_code": "CONTEXT_GATE_FAILED_BREAKOUT"},
        {"ts": now, "event": "entry_rejected", "reason_code": "CONTEXT_GATE_NEW_UNKNOWN"},
    ]

    monkeypatch.setattr(mod, "iter_decision_rows", lambda path=None, max_lines=120_000: fake_rows)

    af = {
        "penalty_engine": {
            "enabled": True,
            "gates": {
                "CONTEXT_GATE_FAILED_BREAKOUT": {"mode": "soft", "penalty": -0.05},
            },
        }
    }
    rep = mod.build_penalty_coverage_report(hours_24=True, hours_168=False, af_cfg=af)
    w = rep["last_24h"]
    assert "CONTEXT_GATE_FAILED_BREAKOUT" in w["mapped_seen_to_config"]
    assert "CONTEXT_GATE_NEW_UNKNOWN" in w["seen_but_not_in_penalty_gates"]
