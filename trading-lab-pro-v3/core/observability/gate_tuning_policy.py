"""Load weights + automation mode for gate tuning engine."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
_CFG_NAMES = ("gate_tuning.v1.json", "gate_tuning.v1.example.json")


def _default_policy() -> dict[str, Any]:
    return {
        "version": 2,
        "automation_mode": "recommend_only",
        "weights": {
            "w_block_share": 0.35,
            "w_stale_pressure": 0.2,
            "w_missed_opportunity": 0.3,
            "w_protective_value": 0.25,
        },
        "min_overblocking_score_for_proposal": 0.12,
        "max_proposals_per_run": 5,
    }


def load_gate_tuning_policy() -> dict[str, Any]:
    base = _default_policy()
    for name in _CFG_NAMES:
        p = _ROOT / "config" / name
        if not p.exists():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                base.update(raw)
        except Exception:
            pass
        break
    return base
