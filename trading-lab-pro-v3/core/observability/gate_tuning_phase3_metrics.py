"""
Throughput + quality metrics cho baseline Phase 3.
Spec: docs/v9/gate_tuning_phase_3_baseline_and_override.md §5–6
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.observability.gate_penalty_coverage import iter_decision_rows
from core.portfolio.models import Portfolio, Position, Trade
from core.observability.tier_outcome_metrics import _fast_stop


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


def load_baseline_throughput_metrics(
    window_hours: float,
    *,
    now_utc: datetime | None = None,
    log_path: Any = None,
) -> dict[str, Any]:
    """
    Trung bình từ cycle_execution_summary trong cửa sổ.
    Trả các key theo spec doc; thiếu nguồn → None + missing_metrics.
    """
    now = now_utc or datetime.now(timezone.utc)
    since = now - timedelta(hours=max(1.0, float(window_hours)))
    rows = iter_decision_rows(log_path)
    missing: list[str] = []
    raw_l: list[float] = []
    sig_l: list[float] = []
    op_l: list[float] = []
    soft_l: list[float] = []
    hard_l: list[float] = []

    for r in rows:
        if str(r.get("event") or "") != "cycle_execution_summary":
            continue
        dt = _parse_ts(str(r.get("ts") or ""))
        if dt is None or dt < since:
            continue
        pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        af = pl.get("anti_freeze") if isinstance(pl.get("anti_freeze"), dict) else {}
        for key, lst, field, src in (
            ("raw_candidates_count", raw_l, "raw_candidates_count", pl),
            ("signals_fired_count", sig_l, "signals_fired_count", pl),
            ("opened_count", op_l, "opened_count", pl),
            ("soft_blocked_count", soft_l, "soft_blocked_count", af),
            ("hard_blocked_count", hard_l, "hard_blocked_count", af),
        ):
            v = src.get(field)
            if v is None:
                continue
            try:
                lst.append(float(v))
            except (TypeError, ValueError):
                pass

    if not raw_l and not sig_l:
        missing.append("throughput_insufficient_cycle_summaries")

    def _avg(xs: list[float]) -> float | None:
        if not xs:
            return None
        return round(sum(xs) / len(xs), 4)

    return {
        "raw_candidates_avg": _avg(raw_l),
        "signals_fired_avg": _avg(sig_l),
        "opened_avg": _avg(op_l),
        "soft_blocked_avg": _avg(soft_l),
        "hard_blocked_avg": _avg(hard_l),
        "cycle_summary_count": len(raw_l) or len(sig_l),
        "missing_metrics": missing,
    }


def load_baseline_quality_metrics(
    db: Session,
    *,
    portfolio_name: str,
    window_hours: float,
    now_utc: datetime | None = None,
    fast_stop_minutes: float = 15.0,
) -> dict[str, Any]:
    """
    Global paper portfolio: fast stopout rate, avg R, avg pnl/trade, close count.
    """
    now = now_utc or datetime.now(timezone.utc)
    cut = now - timedelta(hours=max(1.0, float(window_hours)))
    cut_naive = cut.replace(tzinfo=None)
    missing: list[str] = []

    port = db.scalar(select(Portfolio).where(Portfolio.name == portfolio_name))
    if port is None:
        return {
            "fast_stopout_rate": None,
            "avg_realized_r": None,
            "avg_pnl_per_trade": None,
            "close_trade_count": 0,
            "missing_metrics": ["portfolio_not_found"],
        }

    closes = list(
        db.scalars(
            select(Trade)
            .where(
                Trade.portfolio_id == port.id,
                Trade.action == "close",
                Trade.created_at >= cut_naive,
            )
            .order_by(Trade.created_at.desc())
            .limit(2000)
        )
    )

    rows: list[dict[str, Any]] = []
    for ct in closes:
        op = None
        if ct.position_id:
            op = db.scalar(
                select(Trade).where(
                    Trade.position_id == ct.position_id,
                    Trade.action == "open",
                )
            )
        pnl = float(ct.pnl_usd or 0)
        r = ct.realized_r_multiple
        r_f = float(r) if r is not None else None
        rows.append(
            {
                "pnl_usd": pnl,
                "realized_r": r_f,
                "fast_stop": _fast_stop(op, ct, fast_stop_minutes),
            }
        )

    n = len(rows)
    if n == 0:
        missing.append("quality_no_closes_in_window")
        return {
            "fast_stopout_rate": None,
            "avg_realized_r": None,
            "avg_pnl_per_trade": None,
            "close_trade_count": 0,
            "missing_metrics": missing,
        }

    rs = [x["realized_r"] for x in rows if x["realized_r"] is not None]
    fs = sum(1 for x in rows if x["fast_stop"])
    return {
        "fast_stopout_rate": round(fs / n, 4),
        "avg_realized_r": round(sum(rs) / len(rs), 4) if rs else None,
        "avg_pnl_per_trade": round(sum(x["pnl_usd"] for x in rows) / n, 4),
        "close_trade_count": n,
        "missing_metrics": missing,
    }
