"""
Tóm tắt governance MR experiment + gợi ý promote (keep / test_more / reject) dựa trên scorecard.
"""
from __future__ import annotations

from typing import Any

from core.risk.mr_experiment_config import experiment_applies_for_cycle, load_mr_experiments_config


def build_mr_experiment_governance(
    *,
    scorecard: dict[str, Any] | None,
    is_live_binance_execution: bool,
    base_mr_min_mean_reversion: float | None = None,
) -> dict[str, Any]:
    raw = load_mr_experiments_config()
    enabled = bool(raw.get("enabled", False))
    req_paper = bool(raw.get("require_paper_execution", True))
    applies = experiment_applies_for_cycle(is_live_binance_execution=is_live_binance_execution)

    if not enabled:
        paper_guard_respected = True
    elif req_paper and is_live_binance_execution:
        paper_guard_respected = not applies
    else:
        paper_guard_respected = True

    effective = {
        "mr_min_planned_r_paper_bucket": raw.get("mr_min_planned_r_paper_bucket"),
        "reversal_confirmation_strict_paper_experiment": raw.get("reversal_confirmation_strict_paper_experiment"),
        "base_mean_reversion_min_r_from_config": base_mr_min_mean_reversion,
    }

    rec = "test_more"
    detail = "Chưa đủ scorecard hoặc sample replay — tiếp tục thu log / chạy replay."
    hl = (scorecard or {}).get("highlights") or {}
    n_rep = int((scorecard or {}).get("replays_evaluated") or 0)

    if scorecard and n_rep >= 20:
        strict = bool(hl.get("likely_too_strict_low_r_gate") or hl.get("likely_too_strict_reversal_gate"))
        prot = bool(hl.get("protective_filter_low_r"))
        if prot and not strict:
            rec = "keep"
            detail = "Replay cho thấy filter bảo vệ tốt (good_reject cao), chưa có tín hiệu quá chặt rõ."
        elif strict and enabled:
            rec = "test_more"
            detail = "Experiment đang bật trên paper — so sánh missed_winner vs baseline; chưa promote live."
        elif strict and not enabled:
            rec = "test_more"
            detail = "Missed winner rate cao — bật mr_experiments.v1.json trên paper để thử nới có kiểm soát."
        elif not prot and not strict and n_rep >= 30:
            rec = "keep"
            detail = "Tín hiệu trung tính; giữ rule hiện tại, tăng sample trước khi thay đổi lớn."
    elif scorecard and n_rep < 20:
        rec = "test_more"
        detail = f"Sample replay chỉ {n_rep}; cần ≥20 để khuyến nghị promote ổn định."

    if enabled and not paper_guard_respected:
        rec = "reject"
        detail = "Experiment enabled nhưng đang chạy Binance thật trong khi require_paper_execution=true — tắt hoặc sửa config."

    return {
        "experiment_active": enabled,
        "experiment_applies_runtime": applies,
        "paper_only_guard_configured": req_paper,
        "paper_only_guard_respected": paper_guard_respected,
        "effective_overrides_when_active": effective,
        "promote_recommendation": rec,
        "promote_detail": detail,
    }
