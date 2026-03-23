"""Đọc cờ và cấu hình System v10 — mặc định tắt, không ảnh hưởng v9."""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
_CONFIG_PATH = _ROOT / "config" / "system_v10.v1.json"

_DEFAULT: dict[str, Any] = {
    "version": 1,
    "enabled": False,
    "scanner": {
        "persist_scan_snapshot_path": "data/system_v10_scan_snapshot.json",
        "phase2_all_strategy_market_view": True,
    },
    "observability": {
        "emit_gate_taxonomy_in_logs": True,
    },
    "phase3_opportunity_ranking": {
        "enabled": False,
        "weights": {
            "strategy_score": 0.35,
            "tradability_score": 0.2,
            "execution_readiness_score": 0.2,
            "penalty_tier_score": 0.1,
            "portfolio_fit_score": 0.15,
        },
        "top_n_all_strategy": 30,
        "top_n_execution_scope": 20,
        "missed_min_final_score": 0.45,
        "top_n_missed": 15,
        "advisory_portfolio_fit_default": 0.75,
    },
    "execution": {
        "apply_opportunity_ranking": False,
    },
    "phase35_ranking_validation": {
        "enabled": False,
        "windows_hours": [24, 168],
        "top_reject_codes_n": 12,
        "top_blocked_list_n": 15,
    },
    "phase4a_advisory_router": {
        "enabled": False,
        "why_not_chosen_peer_n": 8,
        "reason_tags_limit": 12,
        "ranking_validation_windows_hours": [24],
        "include_ranking_validation": True,
        "top_reject_codes_n": 8,
        "top_blocked_list_n": 10,
        "persist_last_path": "storage/system_v10_advisory_last.json",
    },
    "phase4b_advisory_outcome_comparison": {
        "enabled": False,
        "horizons_minutes": [15, 60, 240],
        "tie_epsilon_pct": 0.00015,
        "max_advisory_events": 200,
        "klines_limit": 120,
        "max_missed_outperform_samples": 50,
    },
}


def _deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(base)
    for k, v in over.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = deepcopy(v)
    return out


def load_system_v10_config(path: Path | None = None) -> dict[str, Any]:
    p = path or _CONFIG_PATH
    cfg = deepcopy(_DEFAULT)
    if not p.exists():
        return cfg
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            cfg = _deep_merge(cfg, raw)
    except Exception:
        pass
    return cfg


def is_system_v10_enabled(path: Path | None = None) -> bool:
    return bool(load_system_v10_config(path).get("enabled"))
