from __future__ import annotations

from pathlib import Path

from core.system_v10.advisory_router import (
    build_advisory_decision_payload,
    persist_advisory_decision,
    read_last_advisory_decision,
)


def _row(sym: str, strat: str, final: float, tags: list[str] | None = None) -> dict:
    return {
        "symbol": sym,
        "strategy": strat,
        "final_opportunity_score": final,
        "strategy_score": 0.7,
        "tradability_score": 0.7,
        "execution_readiness_score": 1.0,
        "penalty_tier_score": 0.88,
        "portfolio_fit_score": 0.75,
        "reason_tags": tags or ["TAG_A", "TAG_B"],
        "v10_attribution_hints": {},
    }


def test_advisory_chooses_execution_scope_top_first():
    ro = {
        "execution_scope_top": [_row("ETHUSDT", "mean_reversion", 0.91), _row("BTCUSDT", "mean_reversion", 0.85)],
        "all_strategy_top": [_row("SOLUSDT", "mean_reversion", 0.99)],
        "missed_due_to_execution_scope": [],
    }
    pl = build_advisory_decision_payload(
        ranked_opportunities=ro,
        cycle_reality={"signals_fired": [], "opened_positions": []},
        validation_report=None,
        validation_window_labels=[],
        why_not_chosen_peer_n=4,
    )
    assert pl["status"] == "OK"
    ab = pl["advisory_best_candidate"] or {}
    assert ab["symbol"] == "ETHUSDT"
    assert ab["strategy"] == "mean_reversion"
    assert ab["chosen_from_list"] == "execution_scope_top"
    assert ab["top_reason_tags"][:2] == ["TAG_A", "TAG_B"]
    peers = pl["why_not_chosen_for_top_peers"] or []
    assert len(peers) == 1
    assert peers[0]["symbol"] == "BTCUSDT"
    assert peers[0]["why_not_chosen"][0]["code"] == "LOWER_FINAL_OPPORTUNITY_SCORE_VS_CHOSEN"


def test_fallback_all_strategy_when_no_execution_top():
    ro = {
        "execution_scope_top": [],
        "all_strategy_top": [_row("AAVEUSDT", "trend_following", 0.77, tags=["X"])],
        "missed_due_to_execution_scope": [_row("DOGEUSDT", "mean_reversion", 0.95)],
    }
    pl = build_advisory_decision_payload(
        ranked_opportunities=ro,
        cycle_reality={"signals_fired": [], "opened_positions": []},
        validation_report=None,
        validation_window_labels=[],
    )
    ab = pl["advisory_best_candidate"] or {}
    assert ab["symbol"] == "AAVEUSDT"
    assert ab["chosen_from_list"] == "all_strategy_top"
    ctx = pl["missed_due_to_execution_scope_context"] or {}
    assert ctx.get("advisory_used_all_strategy_fallback") is True
    assert (ctx.get("top_missed_due_to_execution_scope") or {}).get("symbol") == "DOGEUSDT"
    stronger = ctx.get("missed_scope_stronger_than_chosen") or []
    assert len(stronger) >= 1
    assert stronger[0]["symbol"] == "DOGEUSDT"


def test_execution_reality_matches_open_and_signal():
    ro = {
        "execution_scope_top": [_row("BTCUSDT", "mean_reversion", 0.9)],
        "all_strategy_top": [],
        "missed_due_to_execution_scope": [],
    }
    cycle = {
        "signals_fired": [{"symbol": "BTCUSDT", "strategy_name": "mean_reversion"}],
        "opened_positions": [{"symbol": "BTCUSDT", "strategy_name": "mean_reversion"}],
        "strategy_scope_in_cycle": ["mean_reversion"],
    }
    pl = build_advisory_decision_payload(
        ranked_opportunities=ro,
        cycle_reality=cycle,
        validation_report=None,
        validation_window_labels=[],
    )
    r = pl["execution_reality_vs_advisory"] or {}
    assert r.get("advisory_opened_match") is True
    assert r.get("advisory_signals_fired_match") is True
    assert r.get("strategy_scope_in_cycle") == ["mean_reversion"]


def test_validation_excerpt_trimmed():
    ro = {
        "execution_scope_top": [_row("X", "mean_reversion", 0.5)],
        "all_strategy_top": [],
        "missed_due_to_execution_scope": [],
    }
    val = {
        "ok": True,
        "snapshot_written_at_unix": 123,
        "windows": {"24h": {"execution_scope_top": {"ranked_keys_n": 1}}},
        "top_ranked_but_blocked": {"24h": []},
    }
    pl = build_advisory_decision_payload(
        ranked_opportunities=ro,
        cycle_reality={"signals_fired": [], "opened_positions": []},
        validation_report=val,
        validation_window_labels=["24h"],
    )
    ex = pl.get("ranking_validation_excerpt") or {}
    assert ex.get("ok") is True
    assert "24h" in (ex.get("windows") or {})


def test_persist_roundtrip(tmp_path: Path):
    p = tmp_path / "adv.json"
    payload = {"schema_phase": 4, "advisory_best_candidate": {"symbol": "Z", "strategy": "mean_reversion"}}
    assert persist_advisory_decision(payload, path=p) is True
    got = read_last_advisory_decision(path=p)
    assert got and got["advisory_best_candidate"]["symbol"] == "Z"


def test_no_ranked_rows_status():
    pl = build_advisory_decision_payload(
        ranked_opportunities={
            "execution_scope_top": [],
            "all_strategy_top": [],
            "missed_due_to_execution_scope": [],
        },
        cycle_reality={"signals_fired": [], "opened_positions": []},
        validation_report=None,
        validation_window_labels=[],
    )
    assert pl["status"] == "NO_RANKED_CANDIDATE"
    assert pl["advisory_best_candidate"] is None
