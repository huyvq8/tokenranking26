"""
MR A/B flags — chỉ áp dụng khi bật và (tuỳ chọn) chỉ trên paper; không sửa file profit/candidate mặc định.
Đọc config/mr_experiments.v1.json nếu có; mẫu: config/mr_experiments.v1.example.json
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
_CFG_PATH = _ROOT / "config" / "mr_experiments.v1.json"


def load_mr_experiments_config() -> dict[str, Any]:
    if not _CFG_PATH.exists():
        return {"enabled": False, "version": 1}
    try:
        return json.loads(_CFG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"enabled": False, "version": 1}


def experiment_applies_for_cycle(*, is_live_binance_execution: bool) -> bool:
    cfg = load_mr_experiments_config()
    if not bool(cfg.get("enabled", False)):
        return False
    if bool(cfg.get("require_paper_execution", True)) and is_live_binance_execution:
        return False
    return True


def _merge_rev_base(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base) if base else {}
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            merged = dict(out[k])
            merged.update(v)
            out[k] = merged
        else:
            out[k] = v
    return out


def build_mr_cycle_overrides(
    *,
    cand_quality_cfg: dict[str, Any],
    guardrails_cfg: dict[str, Any],
    is_live_binance_execution: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Trả về (candidate_quality_effective, guardrails_effective) — shallow/deep copy an toàn cho MR gates.
    """
    cand_eff = copy.deepcopy(cand_quality_cfg) if cand_quality_cfg else {}
    guard_eff = copy.deepcopy(guardrails_cfg) if guardrails_cfg else {}

    if not experiment_applies_for_cycle(is_live_binance_execution=is_live_binance_execution):
        return cand_eff, guard_eff

    x = load_mr_experiments_config()
    by_s = dict(cand_eff.get("min_candidate_r_multiple_by_strategy") or {})
    by_s["mean_reversion"] = float(x.get("mr_min_planned_r_paper_bucket", 0.9) or 0.9)
    cand_eff["min_candidate_r_multiple_by_strategy"] = by_s

    rev = dict(guard_eff.get("mr_reversal_confirmation") or {})
    use_strict = bool(x.get("reversal_confirmation_strict_paper_experiment", False))
    pack = x.get("strict_reversal_overrides") if use_strict else x.get("loose_reversal_overrides")
    if isinstance(pack, dict):
        rev = _merge_rev_base(rev, pack)
    guard_eff["mr_reversal_confirmation"] = rev
    return cand_eff, guard_eff
