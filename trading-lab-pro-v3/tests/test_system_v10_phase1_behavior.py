from __future__ import annotations

import json
from pathlib import Path
from core.observability import decision_log as dl
from core.system_v10.scan_snapshot import maybe_write_system_v10_scan_snapshot, read_system_v10_scan_snapshot


def test_scan_snapshot_not_written_when_v10_off(tmp_path: Path, monkeypatch) -> None:
    cfg = tmp_path / "system_v10.v1.json"
    cfg.write_text(json.dumps({"version": 1, "enabled": False}), encoding="utf-8")
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg)
    out = tmp_path / "scan.json"
    monkeypatch.setattr(
        "core.system_v10.scan_snapshot._snapshot_path",
        lambda: out,
    )
    snap = {"updated_at_unix": 1, "execution_symbols": ["BTC"], "universe_summary": {}}
    assert maybe_write_system_v10_scan_snapshot(snap) is False
    assert not out.exists()


def test_scan_snapshot_written_when_v10_on(tmp_path: Path, monkeypatch) -> None:
    cfg = tmp_path / "system_v10.v1.json"
    cfg.write_text(
        json.dumps(
            {
                "version": 1,
                "enabled": True,
                "scanner": {"persist_scan_snapshot_path": str(tmp_path / "scan.json")},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg)
    p = tmp_path / "scan.json"
    monkeypatch.setattr("core.system_v10.scan_snapshot._snapshot_path", lambda: p)
    snap = {
        "updated_at_unix": 99,
        "execution_symbols": ["BTC"],
        "manual_symbols": ["BTC"],
        "dynamic_symbols": [],
        "strategy_shortlists": {"mean_reversion": ["BTC"]},
        "universe_summary": {"eligible_liquidity_count": 10, "scored_symbols_n": 5},
        "excluded_samples": [],
        "execution_details": [],
    }
    assert maybe_write_system_v10_scan_snapshot(snap) is True
    assert p.exists()
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data.get("version") == 2
    assert data["scanner"]["all_strategy_shortlists"]["mean_reversion"] == ["BTC"]
    assert data["execution_scope"]["execution_symbols"] == ["BTC"]


def test_entry_rejected_no_v10_keys_when_disabled(tmp_path: Path, monkeypatch) -> None:
    logf = tmp_path / "decision_log.jsonl"
    monkeypatch.setattr(dl, "_LOG_PATH", logf)
    cfg = tmp_path / "system_v10.v1.json"
    cfg.write_text(json.dumps({"version": 1, "enabled": False}), encoding="utf-8")
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg)
    dl.log_decision(
        "entry_rejected",
        {"reason": "x"},
        symbol="BTC",
        strategy_name="mean_reversion",
        reason_code="BOT_EDGE_MIN_SCORE",
        skip_entry_reject_dedupe=True,
    )
    line = logf.read_text(encoding="utf-8").strip()
    row = json.loads(line)
    assert "v10_gate_group" not in (row.get("payload") or {})


def test_entry_rejected_has_v10_keys_when_enabled(tmp_path: Path, monkeypatch) -> None:
    logf = tmp_path / "decision_log.jsonl"
    monkeypatch.setattr(dl, "_LOG_PATH", logf)
    cfg = tmp_path / "system_v10.v1.json"
    cfg.write_text(json.dumps({"version": 1, "enabled": True}), encoding="utf-8")
    monkeypatch.setattr("core.system_v10.config._CONFIG_PATH", cfg)
    dl.log_decision(
        "entry_rejected",
        {"reason": "x"},
        symbol="BTC",
        strategy_name="mean_reversion",
        reason_code="BOT_EDGE_MIN_SCORE",
        skip_entry_reject_dedupe=True,
    )
    line = logf.read_text(encoding="utf-8").strip()
    row = json.loads(line)
    pl = row.get("payload") or {}
    assert pl.get("v10_gate_group") == "execution_safety"
    assert pl.get("v10_blocking_stage") == "BOT_EDGE"


def test_read_scan_snapshot_returns_none_for_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "core.system_v10.scan_snapshot._snapshot_path",
        lambda: tmp_path / "nope.json",
    )
    assert read_system_v10_scan_snapshot() is None
