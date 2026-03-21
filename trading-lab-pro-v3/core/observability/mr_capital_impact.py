"""
MR Phase 2: quy đổi expected R → tác động equity (risk_fraction × realized R).
"""
from __future__ import annotations

from collections import defaultdict
from statistics import mean
from typing import Any

from core.observability.mr_entry_analytics import MR_REJECT_CODES
from core.observability.mr_forward_replay import RATED_OUTCOMES

PLANNED_R_BUCKETS = ("<0.70", "0.70-0.85", "0.85-0.99", ">=1.00")


def _planned_r_bucket(pr: float | None) -> str | None:
    if pr is None:
        return None
    try:
        x = float(pr)
    except (TypeError, ValueError):
        return None
    if x < 0.70:
        return "<0.70"
    if x < 0.85:
        return "0.70-0.85"
    if x < 0.99:
        return "0.85-0.99"
    return ">=1.00"


def _risk_fraction_from_snapshot(snap: dict[str, Any] | None) -> float | None:
    if not snap:
        return None
    rf = snap.get("risk_fraction_if_taken")
    if rf is None:
        return None
    try:
        return float(rf)
    except (TypeError, ValueError):
        return None


def _aggregate_capital_slice(
    rows: list[dict[str, Any]],
    *,
    mode: str,
    min_sample: int,
    label: str,
) -> dict[str, Any]:
    """
    mode: 'strict' | 'conservative' — khớp realized_r từ replay row.
    """
    rated = [r for r in rows if r.get("forward_outcome") in RATED_OUTCOMES]
    impacts: list[float] = []
    missing = 0
    for r in rated:
        snap = r.get("capital_snapshot")
        if not isinstance(snap, dict):
            snap = None
        rf = _risk_fraction_from_snapshot(snap)
        if rf is None:
            missing += 1
            continue
        if mode == "strict":
            rv = r.get("realized_r_multiple")
        else:
            rv = r.get("realized_r_conservative")
        if rv is None:
            continue
        try:
            impacts.append(float(rv) * float(rf))
        except (TypeError, ValueError):
            continue

    n = len(impacts)
    assessment = None
    if n >= min_sample:
        ev_eq = mean(impacts)
        if ev_eq > 0.00005:
            assessment = "positive_equity_impact_if_taken"
        elif ev_eq < -0.00005:
            assessment = "negative_equity_impact_if_taken"
        else:
            assessment = "flat_equity_impact"

    return {
        "sample_size_with_sizing": n,
        "replay_rated_n": len(rated),
        "missing_sizing_fraction_rows": missing,
        "expected_equity_impact_if_taken": round(mean(impacts), 8) if impacts else None,
        "assessment": assessment,
        "note": f"{label}: expected_equity ≈ mean(realized_R × risk_fraction); cần mr_reject_sizing_snapshot trong payload.",
    }


def build_mr_capital_impact_summary(
    replay_rows: list[dict[str, Any]],
    *,
    min_sample: int = 6,
) -> dict[str, Any]:
    """replay_rows: output replay_mr_reject_row_detail (có capital_snapshot khi log mới)."""
    by_type: dict[str, list[dict]] = defaultdict(list)
    by_bucket: dict[str, list[dict]] = defaultdict(list)
    by_regime: dict[str, list[dict]] = defaultdict(list)

    for r in replay_rows:
        rc = str(r.get("reason_code") or "")
        by_type[rc].append(r)
        reg = str(r.get("regime") or "unknown")
        by_regime[reg].append(r)
        if rc == "CANDIDATE_LOW_PLANNED_R":
            b = _planned_r_bucket(r.get("planned_r_multiple"))
            if b:
                by_bucket[b].append(r)

    def pack(rows: list[dict[str, Any]], lab: str) -> dict[str, Any]:
        return {
            "strict": _aggregate_capital_slice(rows, mode="strict", min_sample=min_sample, label=f"{lab} strict"),
            "conservative": _aggregate_capital_slice(
                rows, mode="conservative", min_sample=min_sample, label=f"{lab} conservative"
            ),
        }

    by_reject_type: dict[str, Any] = {rc: pack(by_type.get(rc, []), f"reject_type={rc}") for rc in MR_REJECT_CODES}
    by_planned_r_bucket: dict[str, Any] = {
        b: pack(
            [x for x in by_bucket.get(b, []) if x.get("reason_code") == "CANDIDATE_LOW_PLANNED_R"],
            f"bucket={b}",
        )
        for b in PLANNED_R_BUCKETS
    }
    REGIMES = ("risk_off", "balanced", "high_momentum", "unknown")
    by_regime_out: dict[str, Any] = {reg: pack(by_regime.get(reg, []), f"regime={reg}") for reg in REGIMES}

    # Ranking: strict expected_equity by reject_type (ưu tiên sửa nếu dương và |impact| lớn)
    rank = []
    for rc in MR_REJECT_CODES:
        s = by_reject_type[rc]["strict"]
        ev = s.get("expected_equity_impact_if_taken")
        rank.append(
            {
                "reject_type": rc,
                "expected_equity_impact_strict": ev,
                "n_with_sizing": s.get("sample_size_with_sizing"),
                "missing_sizing": s.get("missing_sizing_fraction_rows"),
            }
        )
    rank.sort(
        key=lambda x: (
            x["expected_equity_impact_strict"] is None,
            -(x["expected_equity_impact_strict"] or 0.0),
        )
    )

    return {
        "min_sample": min_sample,
        "global": pack(replay_rows, "global"),
        "by_reject_type": by_reject_type,
        "by_planned_r_bucket": by_planned_r_bucket,
        "by_regime": by_regime_out,
        "priority_if_positive_ev_strict": rank,
    }
