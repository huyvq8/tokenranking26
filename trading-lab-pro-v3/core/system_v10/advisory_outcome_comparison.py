"""
System v10 Phase 4b — so sánh outcome proxy advisory vs execution (chỉ observability).
Không đổi routing; đọc decision_log + klines (khi có).
"""
from __future__ import annotations

import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core.observability.token_opportunity_scanner_health import load_decision_log_rows_recent
from core.system_v10.config import is_system_v10_enabled, load_system_v10_config

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_LOG = _ROOT / "data" / "decision_log.jsonl"


def _parse_decision_ts(row: dict[str, Any]) -> float | None:
    ts = row.get("ts")
    if isinstance(ts, (int, float)):
        return float(ts)
    if isinstance(ts, str) and ts.strip():
        try:
            s = ts.strip().replace("Z", "+00:00")
            d = datetime.fromisoformat(s)
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d.timestamp()
        except Exception:
            return None
    return None


# interval string -> ms per candle
_HORIZON_TO_INTERVAL_MS: dict[str, tuple[str, int]] = {
    "15m": ("15m", 900_000),
    "1h": ("1h", 3_600_000),
    "4h": ("4h", 14_400_000),
}


def is_phase4b_advisory_outcome_comparison_enabled() -> bool:
    if not is_system_v10_enabled():
        return False
    p = load_system_v10_config().get("phase4b_advisory_outcome_comparison") or {}
    return bool(p.get("enabled", False))


def _norm_sym(s: Any) -> str:
    return str(s or "").strip().upper()


def _norm_strat(s: Any) -> str:
    return str(s or "").strip()


def _horizon_labels_from_minutes(minutes: list[int]) -> list[str]:
    m_to_label = {15: "15m", 60: "1h", 240: "4h"}
    out: list[str] = []
    for m in minutes:
        try:
            mi = int(m)
        except Exception:
            continue
        lb = m_to_label.get(mi)
        if lb and lb in _HORIZON_TO_INTERVAL_MS and lb not in out:
            out.append(lb)
    return out if out else ["15m", "1h", "4h"]


def _event_ts_unix(row: dict[str, Any]) -> float | None:
    pl = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    eu = pl.get("emitted_at_unix")
    try:
        if eu is not None:
            return float(eu)
    except Exception:
        pass
    return _parse_decision_ts(row)


def _execution_candidate(payload: dict[str, Any]) -> tuple[str, str, str] | None:
    reality = payload.get("execution_reality_vs_advisory") if isinstance(payload.get("execution_reality_vs_advisory"), dict) else {}
    for o in reality.get("opened_positions_slim") or []:
        if not isinstance(o, dict):
            continue
        sym = _norm_sym(o.get("symbol"))
        st = _norm_strat(o.get("strategy_name") or o.get("strategy"))
        if sym and st:
            return (sym, st, "opened")
    for s in reality.get("signals_fired_slim") or []:
        if not isinstance(s, dict):
            continue
        sym = _norm_sym(s.get("symbol"))
        st = _norm_strat(s.get("strategy_name"))
        if sym and st:
            return (sym, st, "signals_fired")
    return None


def _advisory_candidate(payload: dict[str, Any]) -> tuple[str, str] | None:
    ab = payload.get("advisory_best_candidate")
    if not isinstance(ab, dict):
        return None
    sym = _norm_sym(ab.get("symbol"))
    st = _norm_strat(ab.get("strategy"))
    if not sym or not st:
        return None
    return (sym, st)


def _scope_fallback(payload: dict[str, Any]) -> bool:
    ctx = payload.get("missed_due_to_execution_scope_context")
    if not isinstance(ctx, dict):
        return False
    return bool(ctx.get("advisory_used_all_strategy_fallback"))


def _missed_stronger_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    ctx = payload.get("missed_due_to_execution_scope_context")
    if not isinstance(ctx, dict):
        return []
    rows = ctx.get("missed_scope_stronger_than_chosen")
    return [x for x in rows if isinstance(x, dict)] if isinstance(rows, list) else []


def _regime_from_cycle_summary(pl: dict[str, Any] | None) -> str:
    if not isinstance(pl, dict):
        return "unknown"
    be = pl.get("bot_edge")
    if isinstance(be, dict):
        band = str(be.get("execution_band") or "").strip()
        mode = str(be.get("selected_mode") or "").strip()
        if band and mode:
            return f"{band}:{mode}"
        if band:
            return band
        if mode:
            return mode
    return "unknown"


def forward_close_to_close_return(
    klines: list[Any],
    *,
    t0_unix: float,
    horizon_sec: float,
    interval_ms: int,
) -> float | None:
    """
    Close của nến cuối có close_time <= t0 vs close của nến cuối có close_time <= t0+H.
    """
    if horizon_sec <= 0 or not klines:
        return None
    t0_ms = int(t0_unix * 1000)
    target_ms = t0_ms + int(horizon_sec * 1000)
    kl = sorted(klines, key=lambda k: int(k.open_time_ms))
    anchor_close: float | None = None
    for k in kl:
        end = int(k.open_time_ms) + interval_ms
        if end <= t0_ms:
            anchor_close = float(k.close)
    if anchor_close is None or anchor_close <= 0:
        return None
    horizon_close: float | None = None
    for k in kl:
        end = int(k.open_time_ms) + interval_ms
        if end <= target_ms:
            horizon_close = float(k.close)
    if horizon_close is None or horizon_close <= 0:
        return None
    return (horizon_close - anchor_close) / anchor_close


def _default_fetch_klines(symbol: str, interval: str, limit: int) -> list[Any]:
    try:
        from core.market_data.client import BinanceClient

        return BinanceClient().get_klines(symbol, interval=interval, limit=limit)
    except Exception:
        return []


def _horizon_seconds(label: str) -> float:
    if label == "15m":
        return 900.0
    if label == "1h":
        return 3600.0
    if label == "4h":
        return 14_400.0
    return 0.0


def _classify_comparison(adv_r: float | None, exe_r: float | None, eps: float) -> str:
    if adv_r is None or exe_r is None:
        return "no_comparison"
    d = float(adv_r) - float(exe_r)
    if abs(d) <= eps:
        return "tie"
    if d > 0:
        return "advisory_beats"
    return "execution_beats"


def _bump_nested(
    target: dict[str, dict[str, int]],
    key: str,
    horizon: str,
    field: str,
    inc: int = 1,
) -> None:
    if key not in target:
        target[key] = defaultdict(int)
    target[key][f"{horizon}:{field}"] += inc


def build_advisory_outcome_comparison_report(
    *,
    decision_log_path: Path | None = None,
    now_ts: float | None = None,
    klines_fetcher: Callable[[str, str, int], list[Any]] | None = None,
    horizons: list[str] | None = None,
    tie_epsilon_pct: float | None = None,
    max_advisory_events: int | None = None,
    klines_limit: int | None = None,
) -> dict[str, Any]:
    """
    Quét advisory_decision trong log; với mỗi horizon (15m/1h/4h nếu bật) tính return proxy và so advisory vs execution.
    """
    cfg = load_system_v10_config().get("phase4b_advisory_outcome_comparison") or {}
    minutes = cfg.get("horizons_minutes") or [15, 60, 240]
    h_labels = horizons if horizons is not None else _horizon_labels_from_minutes(list(minutes))
    eps = float(tie_epsilon_pct if tie_epsilon_pct is not None else (cfg.get("tie_epsilon_pct") or 0.00015))
    max_ev = int(max_advisory_events if max_advisory_events is not None else (cfg.get("max_advisory_events") or 200))
    klim = int(klines_limit if klines_limit is not None else (cfg.get("klines_limit") or 120))

    fetcher = klines_fetcher or _default_fetch_klines
    t_now = float(now_ts if now_ts is not None else time.time())
    log_path = decision_log_path or _DEFAULT_LOG
    rows = load_decision_log_rows_recent(log_path)

    # chronological
    def _sort_key(r: dict[str, Any]) -> float:
        t = _parse_decision_ts(r)
        return t if t is not None else 0.0

    rows_sorted = sorted(rows, key=_sort_key)

    last_cycle_pl: dict[str, Any] | None = None
    advisory_rows: list[tuple[float, dict[str, Any], dict[str, Any] | None]] = []
    for r in rows_sorted:
        ev = str(r.get("event") or "").strip()
        if ev == "cycle_execution_summary":
            pl = r.get("payload")
            if isinstance(pl, dict):
                last_cycle_pl = pl
        elif ev == "advisory_decision":
            pl = r.get("payload")
            if isinstance(pl, dict):
                tu = _event_ts_unix(r)
                if tu is not None:
                    advisory_rows.append((tu, pl, last_cycle_pl))
                else:
                    advisory_rows.append((0.0, pl, last_cycle_pl))

    advisory_rows = advisory_rows[-max_ev:]

    overall: dict[str, dict[str, int]] = {h: defaultdict(int) for h in h_labels}
    by_strategy: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_regime: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_scope_fb: dict[str, dict[str, int]] = {
        "fallback_true": defaultdict(int),
        "fallback_false": defaultdict(int),
    }

    missed_outperform_cases: list[dict[str, Any]] = []

    per_event_debug: list[dict[str, Any]] = []

    for t0, payload, cycle_pl in advisory_rows:
        if t0 <= 0:
            continue
        adv = _advisory_candidate(payload)
        exe = _execution_candidate(payload)
        regime = _regime_from_cycle_summary(cycle_pl)
        fb = _scope_fallback(payload)
        fb_key = "fallback_true" if fb else "fallback_false"
        strat_key = adv[1] if adv else "unknown"

        ev_out: dict[str, Any] = {
            "t0_unix": t0,
            "advisory": {"symbol": adv[0], "strategy": adv[1]} if adv else None,
            "execution": {"symbol": exe[0], "strategy": exe[1], "source": exe[2]} if exe else None,
            "horizons": {},
        }

        for h_label in h_labels:
            spec = _HORIZON_TO_INTERVAL_MS.get(h_label)
            if not spec:
                continue
            interval, interval_ms = spec
            hsec = _horizon_seconds(h_label)
            if t_now < t0 + hsec - 1.0:
                overall[h_label]["not_yet_mature"] += 1
                _bump_nested(by_strategy, strat_key, h_label, "not_yet_mature")
                _bump_nested(by_regime, regime, h_label, "not_yet_mature")
                _bump_nested(by_scope_fb, fb_key, h_label, "not_yet_mature")
                ev_out["horizons"][h_label] = {"status": "not_yet_mature"}
                continue

            adv_r: float | None = None
            exe_r: float | None = None
            if adv:
                kl_a = fetcher(adv[0], interval, klim)
                adv_r = forward_close_to_close_return(kl_a, t0_unix=t0, horizon_sec=hsec, interval_ms=interval_ms)
            if exe:
                kl_e = fetcher(exe[0], interval, klim)
                exe_r = forward_close_to_close_return(kl_e, t0_unix=t0, horizon_sec=hsec, interval_ms=interval_ms)

            bucket = _classify_comparison(adv_r, exe_r, eps)
            overall[h_label][bucket] += 1

            _bump_nested(by_strategy, strat_key, h_label, bucket)
            _bump_nested(by_regime, regime, h_label, bucket)
            _bump_nested(by_scope_fb, fb_key, h_label, bucket)

            ev_h: dict[str, Any] = {
                "advisory_return_proxy": adv_r,
                "execution_return_proxy": exe_r,
                "comparison": bucket,
            }
            ev_out["horizons"][h_label] = ev_h

            # missed_scope outperformed: any missed stronger row beats advisory (and execution if present)
            if adv and adv_r is not None:
                for mx in _missed_stronger_rows(payload):
                    msym = _norm_sym(mx.get("symbol"))
                    mst = _norm_strat(mx.get("strategy"))
                    if not msym or not mst:
                        continue
                    kl_m = fetcher(msym, interval, klim)
                    m_r = forward_close_to_close_return(
                        kl_m, t0_unix=t0, horizon_sec=hsec, interval_ms=interval_ms
                    )
                    if m_r is None:
                        continue
                    beats_adv = m_r > float(adv_r) + eps
                    beats_exe = exe_r is None or m_r > float(exe_r) + eps
                    if beats_adv and beats_exe:
                        missed_outperform_cases.append(
                            {
                                "t0_unix": t0,
                                "horizon": h_label,
                                "missed_symbol": msym,
                                "missed_strategy": mst,
                                "missed_return_proxy": m_r,
                                "advisory_return_proxy": adv_r,
                                "execution_return_proxy": exe_r,
                                "advisory_symbol": adv[0],
                                "advisory_strategy": adv[1],
                                "execution_symbol": exe[0] if exe else None,
                                "execution_strategy": exe[1] if exe else None,
                                "scope_fallback": fb,
                            }
                        )

        per_event_debug.append(ev_out)

    def _overall_dict() -> dict[str, Any]:
        out: dict[str, Any] = {}
        for h, ct in overall.items():
            out[h] = {
                "advisory_beats_execution_count": int(ct.get("advisory_beats", 0)),
                "execution_beats_advisory_count": int(ct.get("execution_beats", 0)),
                "tie_count": int(ct.get("tie", 0)),
                "no_comparison_count": int(ct.get("no_comparison", 0)),
                "not_yet_mature_count": int(ct.get("not_yet_mature", 0)),
                "cases_included": int(
                    ct.get("advisory_beats", 0)
                    + ct.get("execution_beats", 0)
                    + ct.get("tie", 0)
                    + ct.get("no_comparison", 0)
                ),
            }
        return out

    def _flatten_breakdown(src: dict[str, dict[str, int]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, sub in src.items():
            out[key] = dict(sub)
        return out

    return {
        "ok": True,
        "schema_phase": "4b",
        "generated_at_unix": int(t_now),
        "horizons": h_labels,
        "tie_epsilon_pct": eps,
        "advisory_events_scanned": len(advisory_rows),
        "overall": _overall_dict(),
        "breakdown_by_advisory_strategy": _flatten_breakdown(by_strategy),
        "breakdown_by_regime": _flatten_breakdown(by_regime),
        "breakdown_by_scope_fallback": {
            k: dict(v) for k, v in by_scope_fb.items()
        },
        "missed_due_to_scope_outperformed": missed_outperform_cases[
            : int(cfg.get("max_missed_outperform_samples", 50) or 50)
        ],
        "missed_due_to_scope_outperformed_total_n": len(missed_outperform_cases),
        "comment": (
            "Return proxy = close-to-close trên cùng khung nến với horizon; Binance klines. "
            "Không phản ánh PnL lệnh hay hướng short/long."
        ),
        "per_event_sample": per_event_debug[-15:],
    }


__all__ = [
    "build_advisory_outcome_comparison_report",
    "forward_close_to_close_return",
    "is_phase4b_advisory_outcome_comparison_enabled",
]
