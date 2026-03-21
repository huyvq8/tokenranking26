"""
Sau entry_rejected (MR long): mô phỏng trên nến 1h — TP hay SL chạm trước (good reject vs missed winner).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from core.observability.mr_reject_payload import capital_snapshot_from_payload


def _bar_ohlc(bar: Any) -> tuple[float, float, float, float] | None:
    try:
        if hasattr(bar, "high"):
            return float(bar.open), float(bar.high), float(bar.low), float(bar.close)
        return float(bar[1]), float(bar[2]), float(bar[3]), float(bar[4])
    except Exception:
        return None


def _reject_dt_ms(row: dict) -> int | None:
    ts = row.get("ts")
    if not ts or not isinstance(ts, str):
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return int(d.timestamp() * 1000)
    except Exception:
        return None


def _open_time_ms(bar: Any) -> int | None:
    try:
        if hasattr(bar, "open_time_ms"):
            return int(bar.open_time_ms)
        return int(bar[0])
    except Exception:
        return None


RATED_OUTCOMES = frozenset({"missed_tp_first", "stopped_first", "ambiguous_same_bar", "neither"})


def _outcome_to_type(outcome: str) -> str:
    m = {
        "missed_tp_first": "tp",
        "stopped_first": "sl",
        "ambiguous_same_bar": "ambiguous",
        "neither": "timeout",
        "no_bars": "no_bars",
        "no_levels": "no_levels",
    }
    return m.get(outcome, "no_bars")


def classify_forward_path_long_detail(
    klines: list,
    *,
    reject_ts_ms: int,
    entry: float,
    stop: float | None,
    take_profit: float | None,
    planned_r_multiple: float | None = None,
) -> dict[str, Any]:
    """
    Trả về outcome, bars_to_outcome, outcome_type (tp/sl/ambiguous/timeout/...),
    realized R (strict + conservative), MFE/MAE theo R, seconds_to_outcome.
    """
    base_no_bars = {
        "outcome": "no_bars",
        "outcome_type": "no_bars",
        "bars_to_outcome": None,
        "bars_after_reject": 0,
        "realized_r_multiple": None,
        "realized_r_conservative": None,
        "max_favorable_excursion_r": None,
        "max_adverse_excursion_r": None,
        "seconds_to_outcome": None,
    }
    base_no_levels = {
        **base_no_bars,
        "outcome": "no_levels",
        "outcome_type": "no_levels",
    }
    if entry <= 0 or not klines:
        return dict(base_no_bars)
    if stop is None or take_profit is None or stop <= 0 or take_profit <= 0:
        return dict(base_no_levels)
    if take_profit <= entry or stop >= entry:
        return dict(base_no_levels)

    r_risk = entry - stop
    if r_risk <= 1e-12:
        return dict(base_no_levels)

    planned_from_prices = (take_profit - entry) / r_risk
    try:
        pr_plan = float(planned_r_multiple) if planned_r_multiple is not None else None
    except (TypeError, ValueError):
        pr_plan = None
    tp_r = pr_plan if pr_plan is not None else planned_from_prices

    path_high = entry
    path_low = entry
    bars_after = 0
    last_close: float | None = None
    last_open_ms: int | None = None
    outcome_bar_open_ms: int | None = None
    final_outcome: str | None = None

    for bar in klines:
        ohlc = _bar_ohlc(bar)
        if not ohlc:
            continue
        ot = _open_time_ms(bar)
        if ot is None or ot < reject_ts_ms:
            continue
        o, h, low, c = ohlc
        bars_after += 1
        path_high = max(path_high, h)
        path_low = min(path_low, low)
        last_close = c
        last_open_ms = ot

        hit_tp = h >= take_profit
        hit_sl = low <= stop
        if hit_tp and hit_sl:
            final_outcome = "ambiguous_same_bar"
            outcome_bar_open_ms = ot
            break
        if hit_tp:
            final_outcome = "missed_tp_first"
            outcome_bar_open_ms = ot
            break
        if hit_sl:
            final_outcome = "stopped_first"
            outcome_bar_open_ms = ot
            break

    if final_outcome is None:
        if bars_after == 0:
            return dict(base_no_bars)
        final_outcome = "neither"
        outcome_bar_open_ms = last_open_ms

    mfe_r = max(0.0, (path_high - entry) / r_risk)
    mae_r = max(0.0, (entry - path_low) / r_risk)

    oc = final_outcome
    otype = _outcome_to_type(oc)

    realized_strict: float | None = None
    realized_cons: float | None = None

    if oc == "missed_tp_first":
        realized_strict = float(tp_r)
        realized_cons = float(tp_r)
    elif oc == "stopped_first":
        realized_strict = -1.0
        realized_cons = -1.0
    elif oc == "ambiguous_same_bar":
        realized_strict = None
        realized_cons = 0.0
    elif oc == "neither":
        if last_close is not None:
            mark_r = (last_close - entry) / r_risk
            realized_cons = float(mark_r)
            realized_strict = float(mark_r)
        else:
            realized_strict = None
            realized_cons = None

    secs: float | None = None
    if outcome_bar_open_ms is not None:
        secs = max(0.0, (outcome_bar_open_ms - reject_ts_ms) / 1000.0)

    bars_to = bars_after if oc in ("missed_tp_first", "stopped_first", "ambiguous_same_bar") else (
        bars_after if oc == "neither" else None
    )

    return {
        "outcome": oc,
        "outcome_type": otype,
        "bars_to_outcome": bars_to,
        "bars_after_reject": bars_after,
        "realized_r_multiple": realized_strict,
        "realized_r_conservative": realized_cons,
        "max_favorable_excursion_r": round(mfe_r, 6),
        "max_adverse_excursion_r": round(mae_r, 6),
        "seconds_to_outcome": round(secs, 3) if secs is not None else None,
        "planned_r_from_prices": round(planned_from_prices, 6),
    }


def classify_forward_path_long(
    klines: list,
    *,
    reject_ts_ms: int,
    entry: float,
    stop: float | None,
    take_profit: float | None,
) -> str:
    return str(
        classify_forward_path_long_detail(
            klines,
            reject_ts_ms=reject_ts_ms,
            entry=entry,
            stop=stop,
            take_profit=take_profit,
        ).get("outcome")
        or "no_bars"
    )


def replay_mr_reject_row_detail(
    row: dict,
    *,
    fetch_klines: Callable[[str, int], list],
) -> dict[str, Any]:
    pl = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    sym = (row.get("symbol") or "").strip().upper()
    rc = (row.get("reason_code") or "").strip()
    if rc not in ("CANDIDATE_LOW_PLANNED_R", "MR_NO_REVERSAL_CONFIRMATION"):
        return {"skipped": True, "reason": "not_mr_reject_code"}
    entry = pl.get("entry_price")
    sl = pl.get("stop_loss")
    tp = pl.get("take_profit")
    try:
        entry_f = float(entry) if entry is not None else 0.0
        sl_f = float(sl) if sl is not None else None
        tp_f = float(tp) if tp is not None else None
    except (TypeError, ValueError):
        return {"skipped": True, "reason": "bad_prices"}
    rts = _reject_dt_ms(row)
    if rts is None or not sym:
        return {"skipped": True, "reason": "no_ts_or_symbol"}
    try:
        klines = fetch_klines(sym, 120)
    except Exception as e:
        return {"skipped": True, "reason": f"klines:{e}"}

    pr_raw = pl.get("planned_r_multiple")
    try:
        pr_f = float(pr_raw) if pr_raw is not None else None
    except (TypeError, ValueError):
        pr_f = None

    det = classify_forward_path_long_detail(
        klines,
        reject_ts_ms=rts,
        entry=entry_f,
        stop=sl_f,
        take_profit=tp_f,
        planned_r_multiple=pr_f,
    )
    oc = str(det.get("outcome") or "")
    quality = ""
    if oc == "missed_tp_first":
        quality = "missed_winner"
    elif oc == "stopped_first":
        quality = "good_reject"
    elif oc == "neither":
        quality = "inconclusive_no_tp_sl_hit"
    elif oc == "ambiguous_same_bar":
        quality = "ambiguous"
    else:
        quality = oc

    native = pl.get("native_signal") if isinstance(pl.get("native_signal"), dict) else {}
    regime = str(native.get("regime") or "unknown").strip().lower() or "unknown"
    if regime not in ("risk_off", "balanced", "high_momentum"):
        regime = "unknown"

    _cap_snap = capital_snapshot_from_payload(pl)
    out: dict[str, Any] = {
        "symbol": sym,
        "reason_code": rc,
        "regime": regime,
        "planned_r_multiple": pr_f,
        "forward_outcome": oc,
        "outcome_type": det.get("outcome_type"),
        "bars_to_outcome": det.get("bars_to_outcome"),
        "bars_after_reject": det.get("bars_after_reject"),
        "reject_quality_hint": quality,
        "realized_r_multiple": det.get("realized_r_multiple"),
        "realized_r_conservative": det.get("realized_r_conservative"),
        "max_favorable_excursion_r": det.get("max_favorable_excursion_r"),
        "max_adverse_excursion_r": det.get("max_adverse_excursion_r"),
        "seconds_to_outcome": det.get("seconds_to_outcome"),
    }
    if _cap_snap is not None:
        out["capital_snapshot"] = _cap_snap
    return out


def replay_mr_reject_row(
    row: dict,
    *,
    fetch_klines: Callable[[str, int], list],
) -> dict[str, Any]:
    d = replay_mr_reject_row_detail(row, fetch_klines=fetch_klines)
    if d.get("skipped"):
        return d
    return {
        "symbol": d["symbol"],
        "reason_code": d["reason_code"],
        "forward_outcome": d["forward_outcome"],
        "reject_quality_hint": d["reject_quality_hint"],
    }
