"""
Nối entry_rejected / entry_gate_soft_fail với shadow_outcome; bucket missed_good / protected_bad / neutral / unknown.
Spec: docs/v9/gate_tuning_phase_2_scoring.md §4, §7–8.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from core.observability.gate_penalty_coverage import iter_decision_rows
from core.observability.gate_tuning_registry import is_never_auto_tune, tunable_gate_codes


def _parse_ts(s: str | None) -> datetime | None:
    if not s or not isinstance(s, str):
        return None
    try:
        x = s.strip().replace("Z", "+00:00")
        d = datetime.fromisoformat(x)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except Exception:
        return None


def _reason_code(r: dict[str, Any]) -> str:
    rc = str(r.get("reason_code") or "").strip()
    if rc:
        return rc
    pl = r.get("payload")
    if isinstance(pl, dict):
        return str(pl.get("reason_code") or "").strip()
    return ""


def _iter_blocked_gate_rows(
    rows: list[dict[str, Any]],
    *,
    since: datetime,
    tunable: frozenset[str],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rows:
        ev = str(r.get("event") or "")
        if ev not in ("entry_rejected", "entry_gate_soft_fail"):
            continue
        rc = _reason_code(r)
        if not rc or rc not in tunable or is_never_auto_tune(rc):
            continue
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None or dt < since:
            continue
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        sym = str(r.get("symbol") or pl.get("symbol") or "").strip().upper()
        strat = str(r.get("strategy_name") or pl.get("strategy") or "").strip()
        if not sym:
            continue
        out.append(
            {
                "gate_code": rc,
                "ts": dt,
                "ts_iso": r.get("ts"),
                "symbol": sym,
                "strategy_name": strat,
                "payload": pl,
            }
        )
    return out


def _shadow_rows(rows: list[dict[str, Any]], *, since: datetime) -> list[tuple[datetime, str, str, dict[str, Any]]]:
    acc: list[tuple[datetime, str, str, dict[str, Any]]] = []
    for r in rows:
        if str(r.get("event") or "") != "shadow_outcome":
            continue
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None or dt < since:
            continue
        sym = str(r.get("symbol") or "").strip().upper()
        strat = str(r.get("strategy_name") or "").strip()
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        acc.append((dt, sym, strat, pl))
    acc.sort(key=lambda x: x[0])
    return acc


def _horizon_bin(followup_minutes: float) -> str:
    m = float(followup_minutes or 0.0)
    if m <= 22.5:
        return "15m"
    if m <= 90.0:
        return "1h"
    return "4h"


def classify_followup_bucket(
    *,
    drift_signed: float,
    entry: float | None,
    stop_loss: float | None,
    take_profit: float | None,
    side: str,
) -> str:
    """
    missed_good | protected_bad | likely_neutral (unknown handled caller when no drift).
    """
    if not isinstance(side, str) and side is not None:
        side = "long"
    d = float(drift_signed)
    if entry is None or entry <= 0:
        if d >= 0.0025:
            return "missed_good"
        if d <= -0.0025:
            return "protected_bad"
        return "likely_neutral"
    try:
        ep = float(entry)
        sl = float(stop_loss) if stop_loss is not None else None
        tp = float(take_profit) if take_profit is not None else None
    except (TypeError, ValueError):
        ep = float(entry)
        sl = tp = None
    risk_pct = abs(ep - sl) / ep if sl is not None and sl > 0 else None
    rew_pct = abs(tp - ep) / ep if tp is not None and tp > 0 else None
    if risk_pct is not None and rew_pct is not None and risk_pct > 1e-8:
        # drift_signed_vs_side: positive = favorable for the trade side (shadow_outcome convention).
        thr_risk = 0.35 * risk_pct
        thr_rew = 0.2 * max(rew_pct, 0.0008)
        if d >= thr_rew or d >= 0.45 * risk_pct:
            return "missed_good"
        if d <= -0.4 * risk_pct:
            return "protected_bad"
        return "likely_neutral"
    if d >= 0.002:
        return "missed_good"
    if d <= -0.002:
        return "protected_bad"
    return "likely_neutral"


def _pick_shadow_followup(
    block: dict[str, Any],
    shadows: list[tuple[datetime, str, str, dict[str, Any]]],
    *,
    max_lag_hours: float = 4.0,
) -> dict[str, Any] | None:
    Tb: datetime = block["ts"]
    sym = block["symbol"]
    strat = block["strategy_name"]
    deadline = Tb + timedelta(hours=max_lag_hours)
    best: tuple[datetime, dict[str, Any]] | None = None
    for dt_o, s, st, pl in shadows:
        if s != sym or st != strat:
            continue
        if dt_o <= Tb or dt_o > deadline:
            continue
        if best is None or dt_o < best[0]:
            best = (dt_o, pl)
    if best is None:
        return None
    return {"outcome_ts": best[0], "payload": best[1]}


def _rate(num: int, den: int) -> float:
    if den <= 0:
        return 0.0
    return max(0.0, min(1.0, num / den))


def _combine_horizon(stats_by_h: dict[str, dict[str, int]]) -> tuple[float, float]:
    """Weighted missed_opportunity and protective rates; renormalize weights if bins empty."""
    wmap = {"15m": 0.2, "1h": 0.5, "4h": 0.3}
    wm, wp, ws = 0.0, 0.0, 0.0
    for h, w in wmap.items():
        st = stats_by_h.get(h) or {}
        n = int(st.get("n") or 0)
        if n <= 0:
            continue
        wm += w * _rate(int(st.get("missed") or 0), n)
        wp += w * _rate(int(st.get("prot") or 0), n)
        ws += w
    if ws <= 0:
        return 0.0, 0.0
    return wm / ws, wp / ws


def compute_followup_by_gate(
    rows: list[dict[str, Any]] | None = None,
    *,
    hours: float = 24.0,
    log_path: Any = None,
    tunable_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=max(1.0, hours))
    rows = rows if rows is not None else iter_decision_rows(log_path)
    tunable = tunable_gate_codes(tunable_cfg)
    blocked = _iter_blocked_gate_rows(rows, since=since, tunable=tunable)
    shadows = _shadow_rows(rows, since=since)

    by_gate: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for b in blocked:
        by_gate[b["gate_code"]].append(b)

    out: dict[str, Any] = {"window_hours": hours, "since_utc": since.strftime("%Y-%m-%dT%H:%M:%SZ"), "gates": {}}

    for gate, events in by_gate.items():
        sample_size = len(events)
        matched = 0
        stats_by_h: dict[str, dict[str, int]] = defaultdict(lambda: {"missed": 0, "prot": 0, "neutral": 0, "n": 0})
        unknown = 0

        for b in events:
            sh = _pick_shadow_followup(b, shadows)
            if sh is None:
                unknown += 1
                continue
            pls = sh["payload"]
            try:
                drift = float(pls.get("drift_signed_vs_side", 0.0))
            except (TypeError, ValueError):
                unknown += 1
                continue
            matched += 1
            plb = b.get("payload") or {}
            mins = float(pls.get("followup_after_minutes") or 15.0)
            hb = _horizon_bin(mins)
            side = str(plb.get("side") or "long")
            try:
                ep = float(plb.get("entry_price")) if plb.get("entry_price") is not None else None
            except (TypeError, ValueError):
                ep = None
            try:
                sl = float(plb.get("stop_loss")) if plb.get("stop_loss") is not None else None
            except (TypeError, ValueError):
                sl = None
            try:
                tp = float(plb.get("take_profit")) if plb.get("take_profit") is not None else None
            except (TypeError, ValueError):
                tp = None
            bucket = classify_followup_bucket(
                drift_signed=drift,
                entry=ep,
                stop_loss=sl,
                take_profit=tp,
                side=side,
            )
            st = stats_by_h[hb]
            st["n"] = int(st["n"]) + 1
            if bucket == "missed_good":
                st["missed"] = int(st["missed"]) + 1
            elif bucket == "protected_bad":
                st["prot"] = int(st["prot"]) + 1
            else:
                st["neutral"] = int(st["neutral"]) + 1

        coverage = matched / sample_size if sample_size else 0.0
        missed_score, prot_score = _combine_horizon(stats_by_h)

        out["gates"][gate] = {
            "sample_size": sample_size,
            "matched_followups": matched,
            "unknown_followup": unknown,
            "followup_coverage": round(coverage, 4),
            "missed_opportunity_score": round(missed_score, 4),
            "protective_value": round(prot_score, 4),
            "by_horizon": {k: dict(v) for k, v in stats_by_h.items()},
        }
    return out
