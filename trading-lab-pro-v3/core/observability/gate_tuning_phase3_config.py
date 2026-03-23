"""Load Phase 3 auto-apply scope / rollback / conservative rules. Spec: docs/v9/gate_tuning_phase_3_prep.md"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
_CFG_NAMES = ("gate_tuning_phase3.v1.json", "gate_tuning_phase3.v1.example.json")


def _defaults() -> dict[str, Any]:
    return {
        "version": 1,
        "enabled": False,
        "conservative_apply": {
            "max_gates_with_active_ttl": 1,
            "one_action_per_apply": True,
            "forbidden_action_combos": [
                ["mode_change", "threshold_change"],
                ["mode_change", "penalty_delta"],
            ],
            "allowed_single_actions": [
                "penalty_delta",
                "threshold_relax",
                "threshold_tighten",
                "mode_soft_only",
            ],
        },
        "baseline": {
            "snapshot_timing": "immediately_before_apply",
            "baseline_window_hours": 168,
            "fail_on_non_empty_missing_metrics": False,
            "required_metrics": [
                "raw_candidates_avg",
                "signals_fired_avg",
                "opened_avg",
                "soft_blocked_avg",
                "hard_blocked_avg",
                "fast_stopout_rate",
                "avg_realized_r",
                "avg_pnl_per_trade",
                "close_trade_count",
            ],
        },
        "confirmation": {
            "min_close_trades_for_confirmed_good": 12,
            "min_elapsed_minutes_for_confirmed_good": 180,
            "min_close_trades_before_any_confirmation": 5,
            "note": "Không confirmed_good chỉ vì 1–2 lệnh đẹp.",
        },
    }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> None:
    for k, v in override.items():
        if k in base and isinstance(base[k], dict) and isinstance(v, dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


def load_gate_tuning_phase3_config() -> dict[str, Any]:
    base = deepcopy(_defaults())
    for name in _CFG_NAMES:
        p = _ROOT / "config" / name
        if not p.exists():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                _deep_merge(base, raw)
        except Exception:
            pass
        break
    return base
