"""Điểm fit theo từng strategy + reason codes (Phase 2) — heuristic từ ticker + feature."""
from __future__ import annotations

from typing import Any

STRATEGIES = (
    "mean_reversion",
    "trend_following",
    "breakout_momentum",
    "liquidity_sweep_reversal",
)


def _ticker_pct(row: dict[str, Any]) -> float:
    try:
        return float(row.get("priceChangePercent", 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def _ticker_vol(row: dict[str, Any]) -> float:
    try:
        return float(row.get("quoteVolume", 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def score_mean_reversion(row: dict[str, Any], feat: dict[str, Any]) -> tuple[float, list[str]]:
    reasons: list[str] = []
    pct = _ticker_pct(row)
    score = 0.25
    if pct <= -4:
        score += 0.22
        reasons.append("MR_LARGE_NEGATIVE_24H")
    elif pct <= -2:
        score += 0.12
        reasons.append("MR_MODERATE_NEGATIVE_24H")
    pos = float(feat.get("pos_in_range_24h") or 0.5)
    if pos < 0.35:
        score += 0.18
        reasons.append("MR_DEEP_EXTENSION")
    atrp = float(feat.get("atr_pct") or 0)
    if atrp >= 0.012:
        score += 0.12
        reasons.append("MR_ATR_OK")
    qv = _ticker_vol(row)
    if qv >= 20_000_000:
        score += 0.1
        reasons.append("MR_GOOD_LIQUIDITY")
    return min(1.0, score), reasons


def score_trend_following(row: dict[str, Any], feat: dict[str, Any]) -> tuple[float, list[str]]:
    reasons = []
    pct = _ticker_pct(row)
    slope = float(feat.get("slope_6bar_pct") or 0)
    score = 0.22
    if abs(pct) >= 2 and (pct > 0) == (slope > 0):
        score += 0.2
        reasons.append("TREND_PERSISTENT_DIRECTION")
    if abs(slope) >= 0.008:
        score += 0.18
        reasons.append("TREND_EMA_SLOPE_STRONG")
    last = float(feat.get("close_last") or 0)
    sma = float(feat.get("sma20") or last)
    if last and sma and (last - sma) / last * (1 if pct >= 0 else -1) > 0.002:
        score += 0.15
        reasons.append("TREND_CONTINUATION_FRIENDLY")
    return min(1.0, score), reasons


def score_breakout_momentum(row: dict[str, Any], feat: dict[str, Any]) -> tuple[float, list[str]]:
    reasons = []
    comp = float(feat.get("compression_ratio") or 1.0)
    pct = abs(_ticker_pct(row))
    score = 0.2
    if comp < 0.45:
        score += 0.22
        reasons.append("BREAKOUT_COMPRESSION")
    if pct >= 3:
        score += 0.18
        reasons.append("BREAKOUT_PRESSURE_BUILDING")
    qv = _ticker_vol(row)
    if qv >= 25_000_000:
        score += 0.14
        reasons.append("BREAKOUT_VOLUME_READY")
    if feat.get("range_mean_15m") is not None:
        score += 0.06
        reasons.append("BREAKOUT_15M_CONTEXT")
    return min(1.0, score), reasons


def score_liquidity_sweep(row: dict[str, Any], feat: dict[str, Any]) -> tuple[float, list[str]]:
    reasons = []
    wl = float(feat.get("wick_ratio_lower") or 0)
    wu = float(feat.get("wick_ratio_upper") or 0)
    score = 0.2
    if wl >= 1.8:
        score += 0.28
        reasons.append("SWEEP_LONG_LOWER_WICK")
    if wu >= 1.8:
        score += 0.2
        reasons.append("SWEEP_UPPER_WICK")
    pos = float(feat.get("pos_in_range_24h") or 0.5)
    if pos > 0.55 and wl >= 1.2:
        score += 0.15
        reasons.append("SWEEP_RECLAIM_PRESENT")
    qv = _ticker_vol(row)
    if qv >= 15_000_000:
        score += 0.12
        reasons.append("SWEEP_LIQUIDITY_GOOD")
    return min(1.0, score), reasons


_SCORERS = {
    "mean_reversion": score_mean_reversion,
    "trend_following": score_trend_following,
    "breakout_momentum": score_breakout_momentum,
    "liquidity_sweep_reversal": score_liquidity_sweep,
}


def score_symbol_all(
    row: dict[str, Any],
    feat: dict[str, Any],
    thresholds: dict[str, float],
    single_strategy: str | None,
) -> dict[str, Any]:
    """Trả về scores, best_strategy, reasons map, passes threshold map."""
    scores: dict[str, float] = {}
    reasons: dict[str, list[str]] = {}
    for name in STRATEGIES:
        if single_strategy and name != single_strategy:
            continue
        fn = _SCORERS[name]
        s, r = fn(row, feat)
        scores[name] = s
        reasons[name] = r
    best = ""
    best_v = -1.0
    for n, v in scores.items():
        if v > best_v:
            best_v = v
            best = n
    pass_th: dict[str, bool] = {}
    for n, v in scores.items():
        th = float(thresholds.get(n, 0.5))
        pass_th[n] = v >= th
    return {
        "scores": scores,
        "reasons": reasons,
        "best_strategy": best,
        "best_score": best_v,
        "pass_threshold": pass_th,
    }


def build_strategy_shortlists(
    scored_rows: list[dict[str, Any]],
    per_strategy_cap: dict[str, int],
    thresholds: dict[str, float],
    single_strategy: str | None,
) -> dict[str, list[str]]:
    """Mỗi strategy: top cap symbol vượt ngưỡng, sort theo score."""
    out: dict[str, list[str]] = {k: [] for k in STRATEGIES}
    for name in STRATEGIES:
        if single_strategy and name != single_strategy:
            continue
        th = float(thresholds.get(name, 0.5))
        cap = max(0, int(per_strategy_cap.get(name, 8)))
        cands = [(r["symbol"], float(r["scores"].get(name, 0))) for r in scored_rows]
        cands = [(s, v) for s, v in cands if v >= th]
        cands.sort(key=lambda x: x[1], reverse=True)
        out[name] = [s for s, _ in cands[:cap]]
    return out


def rank_symbols_by_best_score(
    scored_rows: list[dict[str, Any]],
    single_strategy: str | None,
) -> list[str]:
    """Thứ tự ưu tiên dynamic: best_score giảm dầu; tie-break theo symbol."""
    rows = list(scored_rows)
    if single_strategy:
        rows.sort(
            key=lambda r: (float(r["scores"].get(single_strategy, 0)), r["symbol"]),
            reverse=True,
        )
    else:
        rows.sort(key=lambda r: (float(r.get("best_score", 0)), r["symbol"]), reverse=True)
    return [r["symbol"] for r in rows]
