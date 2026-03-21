"""
MR v2 Phase 1: expected R từ forward replay (strict vs conservative), theo reject_type / bucket / regime.
"""
from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Any, Literal

from core.observability.mr_entry_analytics import MR_REJECT_CODES
from core.observability.mr_forward_replay import RATED_OUTCOMES

REGIMES = ("risk_off", "balanced", "high_momentum", "unknown")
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


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 6) if xs else None


def _median(xs: list[float]) -> float | None:
    return round(float(median(xs)), 6) if xs else None


def _aggregate_ev_slice(
    rows: list[dict[str, Any]],
    *,
    include_timeout_mark_to_market: bool,
    min_sample: int,
    label: str,
) -> dict[str, Any]:
    """rows: replay_mr_reject_row_detail dicts (not skipped)."""
    rated = [r for r in rows if r.get("forward_outcome") in RATED_OUTCOMES]
    n_rated = len(rated)

    def collect(mode: Literal["strict", "conservative"]) -> tuple[list[float], list[float], list[float]]:
        vals: list[float] = []
        mfes: list[float] = []
        maes: list[float] = []
        for r in rated:
            if mode == "strict":
                oc = r.get("forward_outcome")
                if oc == "neither" and not include_timeout_mark_to_market:
                    continue
                v = r.get("realized_r_multiple")
            else:
                v = r.get("realized_r_conservative")
            if v is None:
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            vals.append(fv)
            mfe = r.get("max_favorable_excursion_r")
            if mfe is not None:
                try:
                    mfes.append(float(mfe))
                except (TypeError, ValueError):
                    pass
            mae = r.get("max_adverse_excursion_r")
            if mae is not None:
                try:
                    maes.append(float(mae))
                except (TypeError, ValueError):
                    pass
        return vals, mfes, maes

    strict_vals, strict_mfes, strict_maes = collect("strict")
    cons_vals, cons_mfes, cons_maes = collect("conservative")

    def pack(vals: list[float], mfes: list[float], maes: list[float], *, mode: str) -> dict[str, Any]:
        n = len(vals)
        wins = sum(1 for x in vals if x > 0)
        losses = sum(1 for x in vals if x < 0)
        zeros = sum(1 for x in vals if x == 0)
        pos05 = sum(1 for m in mfes if m >= 0.5)
        pos10 = sum(1 for m in mfes if m >= 1.0)
        assessment = None
        if n >= min_sample:
            ev = _mean(vals) or 0.0
            if ev > 0.08:
                assessment = "positive_ev_if_taken"
            elif ev < -0.05:
                assessment = "negative_ev_if_taken"
            else:
                assessment = "mixed_or_flat_ev"
        note = f"{label} [{mode}]: n={n}"
        if mode == "strict" and not include_timeout_mark_to_market:
            note += "; timeout/neither excluded unless include_timeout_mark_to_market"
        if mode == "conservative":
            note += "; ambiguous→0R, timeout→mark-to-close"
        return {
            "sample_size": n,
            "win_rate_if_taken": round(wins / n, 4) if n else None,
            "loss_rate_if_taken": round(losses / n, 4) if n else None,
            "flat_rate_if_taken": round(zeros / n, 4) if n else None,
            "avg_realized_r": _mean(vals),
            "median_realized_r": _median(vals),
            "expected_r_if_taken": _mean(vals),
            "avg_mfe_r": _mean(mfes),
            "avg_mae_r": _mean(maes),
            "positive_excursion_rate_0_5r": round(pos05 / len(mfes), 4) if mfes else None,
            "positive_excursion_rate_1_0r": round(pos10 / len(mfes), 4) if mfes else None,
            "assessment": assessment,
            "note": note,
        }

    strict_pack = pack(strict_vals, strict_mfes, strict_maes, mode="strict")
    cons_pack = pack(cons_vals, cons_mfes, cons_maes, mode="conservative")

    return {
        "replay_rated_n": n_rated,
        "strict": strict_pack,
        "conservative": cons_pack,
    }


def build_mr_ev_summary(
    replay_rows: list[dict[str, Any]],
    *,
    include_timeout_mark_to_market: bool = False,
    min_sample: int = 8,
) -> dict[str, Any]:
    """
    replay_rows: output đầy đủ từ replay_mr_reject_row_detail (không skipped, có forward_outcome rated).
    """
    notes: list[str] = []
    if not replay_rows:
        notes.append("Không có replay rows — chạy scorecard replay trước.")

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

    global_slice = _aggregate_ev_slice(
        replay_rows,
        include_timeout_mark_to_market=include_timeout_mark_to_market,
        min_sample=min_sample,
        label="global",
    )

    by_reject_type: dict[str, Any] = {}
    for rc in MR_REJECT_CODES:
        by_reject_type[rc] = _aggregate_ev_slice(
            by_type.get(rc, []),
            include_timeout_mark_to_market=include_timeout_mark_to_market,
            min_sample=min_sample,
            label=f"reject_type={rc}",
        )

    by_planned_r_bucket: dict[str, Any] = {}
    for b in PLANNED_R_BUCKETS:
        sub = [x for x in by_bucket.get(b, []) if x.get("reason_code") == "CANDIDATE_LOW_PLANNED_R"]
        by_planned_r_bucket[b] = _aggregate_ev_slice(
            sub,
            include_timeout_mark_to_market=include_timeout_mark_to_market,
            min_sample=min_sample,
            label=f"planned_r_bucket={b}",
        )

    by_regime_out: dict[str, Any] = {}
    for reg in REGIMES:
        by_regime_out[reg] = _aggregate_ev_slice(
            by_regime.get(reg, []),
            include_timeout_mark_to_market=include_timeout_mark_to_market,
            min_sample=min_sample,
            label=f"regime={reg}",
        )

    return {
        "include_timeout_mark_to_market": include_timeout_mark_to_market,
        "min_sample": min_sample,
        "global": global_slice,
        "by_reject_type": by_reject_type,
        "by_planned_r_bucket": by_planned_r_bucket,
        "by_regime": by_regime_out,
        "notes": notes,
    }
