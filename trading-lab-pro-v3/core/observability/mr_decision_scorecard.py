"""
MR decision-grade scorecard: rates từ forward replay, bucket planned R, tách regime.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from core.observability.mr_entry_analytics import MR_REJECT_CODES, _parse_ts, summarize_mr_rejects
from core.observability.mr_capital_impact import build_mr_capital_impact_summary
from core.observability.mr_ev_engine import build_mr_ev_summary
from core.observability.mr_forward_replay import RATED_OUTCOMES, replay_mr_reject_row_detail

PLANNED_R_BUCKETS = ("<0.70", "0.70-0.85", "0.85-0.99", ">=1.00")
REGIMES = ("risk_off", "balanced", "high_momentum", "unknown")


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


def _aggregate_replay_results(
    replay_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """replay_rows: output từ replay_mr_reject_row_detail (không skipped)."""
    rated = [r for r in replay_rows if r.get("forward_outcome") in RATED_OUTCOMES]
    n = len(rated)
    if n == 0:
        return {
            "replay_sample_size": 0,
            "good_reject_rate": None,
            "missed_winner_rate": None,
            "ambiguous_rate": None,
            "neither_rate": None,
            "avg_bars_to_outcome": None,
            "sample_size_note": "Không có replay hợp lệ (no_bars/no_levels hoặc chưa chạy).",
        }

    def _cnt(oc: str) -> int:
        return sum(1 for r in rated if r.get("forward_outcome") == oc)

    missed = _cnt("missed_tp_first")
    good = _cnt("stopped_first")
    amb = _cnt("ambiguous_same_bar")
    neith = _cnt("neither")

    decisive = [r for r in rated if r.get("forward_outcome") in ("missed_tp_first", "stopped_first", "ambiguous_same_bar")]
    bars_vals = [int(r["bars_to_outcome"]) for r in decisive if r.get("bars_to_outcome") is not None]
    avg_b = round(sum(bars_vals) / len(bars_vals), 3) if bars_vals else None

    note = (
        f"Denominator = {n} replays với outcome trong {{{', '.join(sorted(RATED_OUTCOMES))}}}. "
        f"Loại trừ skipped / no_levels trước reject window."
    )

    return {
        "replay_sample_size": n,
        "good_reject_rate": round(good / n, 4),
        "missed_winner_rate": round(missed / n, 4),
        "ambiguous_rate": round(amb / n, 4),
        "neither_rate": round(neith / n, 4),
        "avg_bars_to_outcome": avg_b,
        "sample_size_note": note,
    }


def _scorecard_for_subset(
    replay_rows: list[dict[str, Any]],
    *,
    count_24h: int,
    count_7d: int,
    reject_type: str,
) -> dict[str, Any]:
    agg = _aggregate_replay_results(replay_rows)
    return {
        "reject_type": reject_type,
        "count_24h": count_24h,
        "count_7d": count_7d,
        **agg,
    }


def build_mr_decision_scorecard(
    all_rows: list[dict],
    *,
    fetch_klines: Callable[[str, int], list],
    max_replays: int = 100,
    now: datetime | None = None,
    ev_include_timeout_mark_to_market: bool = False,
    ev_min_sample: int = 8,
) -> dict[str, Any]:
    """
    Chạy forward replay lên tối đa `max_replays` reject MR gần nhất trong 7d (ưu tiên mới).
    """
    now = now or datetime.now(timezone.utc)
    cut7d = now - timedelta(days=7)
    recent = []
    for r in all_rows:
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None or dt < cut7d:
            continue
        recent.append(r)
    recent.sort(key=lambda x: str(x.get("ts") or ""), reverse=True)
    candidates = recent[: max(1, max_replays)]

    replay_results: list[dict[str, Any]] = []
    for r in candidates:
        d = replay_mr_reject_row_detail(r, fetch_klines=fetch_klines)
        if d.get("skipped"):
            continue
        if d.get("forward_outcome") in ("no_bars", "no_levels"):
            continue
        replay_results.append(d)

    base = summarize_mr_rejects(all_rows, now=now)
    c24 = base.get("count_24h") or {}
    c7 = base.get("count_7d") or {}

    by_type: dict[str, list[dict]] = defaultdict(list)
    by_bucket: dict[str, list[dict]] = defaultdict(list)
    by_regime: dict[str, list[dict]] = defaultdict(list)

    for d in replay_results:
        rc = str(d.get("reason_code") or "")
        by_type[rc].append(d)
        reg = str(d.get("regime") or "unknown")
        by_regime[reg].append(d)
        if rc == "CANDIDATE_LOW_PLANNED_R":
            b = _planned_r_bucket(d.get("planned_r_multiple"))
            if b:
                by_bucket[b].append(d)

    reject_types: dict[str, Any] = {}
    for rc in MR_REJECT_CODES:
        subset = by_type.get(rc, [])
        reject_types[rc] = _scorecard_for_subset(
            subset,
            count_24h=int(c24.get(rc, 0)),
            count_7d=int(c7.get(rc, 0)),
            reject_type=rc,
        )

    bucket_stats: dict[str, Any] = {}
    for b in PLANNED_R_BUCKETS:
        subset = [x for x in by_bucket.get(b, []) if x.get("reason_code") == "CANDIDATE_LOW_PLANNED_R"]
        agg = _aggregate_replay_results(subset)
        bucket_stats[b] = {
            "replay_sample_in_bucket": agg["replay_sample_size"],
            "missed_winner_rate": agg["missed_winner_rate"],
            "good_reject_rate": agg["good_reject_rate"],
            "note": "Chỉ CANDIDATE_LOW_PLANNED_R có planned_R trong bucket.",
        }

    cut24 = now - timedelta(hours=24)
    regime_7d: dict[str, int] = defaultdict(int)
    regime_24h: dict[str, int] = defaultdict(int)
    for r in all_rows:
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None:
            continue
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        native = pl.get("native_signal") if isinstance(pl.get("native_signal"), dict) else {}
        reg = str(native.get("regime") or "unknown").strip().lower() or "unknown"
        if reg not in ("risk_off", "balanced", "high_momentum"):
            reg = "unknown"
        if dt >= cut7d:
            regime_7d[reg] += 1
        if dt >= cut24:
            regime_24h[reg] += 1

    regime_stats: dict[str, Any] = {}
    for reg in REGIMES:
        subset = by_regime.get(reg, [])
        regime_stats[reg] = _scorecard_for_subset(
            subset,
            count_24h=int(regime_24h.get(reg, 0)),
            count_7d=int(regime_7d.get(reg, 0)),
            reject_type=f"all_mr|regime={reg}",
        )

    n_rep = len(replay_results)
    low_r_card = reject_types.get("CANDIDATE_LOW_PLANNED_R", {})
    low_r_n = int(low_r_card.get("replay_sample_size") or 0)
    high_strict = bool(
        low_r_n >= 15
        and low_r_card.get("missed_winner_rate") is not None
        and float(low_r_card["missed_winner_rate"]) >= 0.35
    )
    protective = bool(
        low_r_n >= 12
        and low_r_card.get("good_reject_rate") is not None
        and float(low_r_card["good_reject_rate"]) >= 0.40
    )
    rev_card = reject_types.get("MR_NO_REVERSAL_CONFIRMATION", {})
    rev_n = int(rev_card.get("replay_sample_size") or 0)
    rev_strict = bool(
        rev_n >= 12
        and rev_card.get("missed_winner_rate") is not None
        and float(rev_card["missed_winner_rate"]) >= 0.38
    )

    strict_msgs = []
    if high_strict:
        strict_msgs.append("Low R: missed_winner ≥35% (n≥15) — thử nới paper (min R / mr_experiments).")
    if rev_strict:
        strict_msgs.append("Reversal: missed_winner ≥38% (n≥12) — xem lại reversal_confirmation trên paper.")

    highlights = {
        "likely_too_strict_low_r_gate": high_strict,
        "likely_too_strict_reversal_gate": rev_strict,
        "likely_too_strict_detail": " | ".join(strict_msgs) if strict_msgs else None,
        "protective_filter_low_r": protective,
        "protective_filter_detail": (
            "Low R gate: good_reject_rate ≥ 40% & replay n≥12 — filter đang bảo vệ tốt."
            if protective
            else None
        ),
    }

    ev_summary = build_mr_ev_summary(
        replay_results,
        include_timeout_mark_to_market=ev_include_timeout_mark_to_market,
        min_sample=ev_min_sample,
    )
    capital_impact_summary = build_mr_capital_impact_summary(replay_results, min_sample=ev_min_sample)

    return {
        "generated_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "replay_candidates_7d": len(recent),
        "replays_evaluated": n_rep,
        "replays_skipped_or_no_path": len(candidates) - n_rep,
        "reject_types": reject_types,
        "planned_r_buckets_low_r_only": bucket_stats,
        "by_regime": regime_stats,
        "highlights": highlights,
        "ev_summary": ev_summary,
        "capital_impact_summary": capital_impact_summary,
        "methodology_note": (
            "Forward replay: long, TP/SL từ payload reject; pessimistic nếu cùng nến chạm TP+SL. "
            "Chỉ nến 1h sau ts reject; reject cũ hơn window klines → ít dữ liệu. "
            "ev_summary: expected R if taken (strict excludes timeout/neither mark unless ev_include_timeout; conservative uses ambiguous→0R). "
            "capital_impact_summary: expected equity impact ≈ R × risk_fraction từ mr_reject_sizing_snapshot trong payload (log mới)."
        ),
    }


def near_miss_regime_breakdown(near_miss_rows: list[dict]) -> list[dict[str, Any]]:
    """Đếm near-miss 7d theo regime × reason_code."""
    by: dict[tuple[str, str], int] = defaultdict(int)
    for r in near_miss_rows:
        reg = str(r.get("regime") or "unknown")
        rc = str(r.get("reason_code") or "?")
        by[(reg, rc)] += 1
    out = [
        {"regime": k[0], "reason_code": k[1], "count": v}
        for k, v in sorted(by.items(), key=lambda x: (-x[1], x[0][0], x[0][1]))
    ]
    return out
