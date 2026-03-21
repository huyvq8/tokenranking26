"""
Audit profit path cho mean_reversion đã đóng: TP lý thuyết vs exit, MFE/MAE journal, learned TP cap,
MOVE_SL từ decision_log (BE trước 50% đường TP, thời gian tới lần kéo SL đầu).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.portfolio.models import Portfolio, Position, Trade
from core.journal.models import JournalEntry
from core.reflection.sl_tp_update import get_learned_max_tp_pct
from core.observability.decision_log_events import load_move_sl_events


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        return None


def _first_move_sl_by_position(events: list[dict]) -> dict[int, dict[str, Any]]:
    sorted_ev = sorted(events, key=lambda x: str(x.get("ts") or ""))
    first: dict[int, dict[str, Any]] = {}
    for e in sorted_ev:
        pl = e.get("payload") if isinstance(e.get("payload"), dict) else {}
        pid = pl.get("position_id")
        if pid is None:
            continue
        try:
            pk = int(pid)
        except (TypeError, ValueError):
            continue
        if pk not in first:
            first[pk] = {**pl, "_event_ts": e.get("ts")}
    return first


def mr_closed_trades_audit(
    db: Session,
    *,
    portfolio_name: str = "Paper Portfolio",
    limit: int = 150,
) -> dict[str, Any]:
    port = db.scalar(select(Portfolio).where(Portfolio.name == portfolio_name))
    if not port:
        return {"error": "portfolio not found"}

    move_events = load_move_sl_events(strategy_name="mean_reversion")
    first_move = _first_move_sl_by_position(move_events)

    q = (
        select(Trade, Position)
        .join(Position, Trade.position_id == Position.id)
        .where(
            Trade.portfolio_id == port.id,
            Trade.action == "close",
            Position.strategy_name == "mean_reversion",
        )
        .order_by(Trade.created_at.desc())
        .limit(limit)
    )
    rows = list(db.execute(q).all())

    out_rows: list[dict[str, Any]] = []
    be_before_half = 0
    n_with_move = 0
    secs_to_first: list[float] = []

    for t, pos in rows:
        entry = float(pos.entry_price or 0)
        exit_p = float(t.price or 0)
        tp = float(pos.take_profit) if pos.take_profit is not None else None
        ini_sl = float(pos.initial_stop_loss) if pos.initial_stop_loss is not None else (
            float(pos.stop_loss) if pos.stop_loss is not None else None
        )
        side = (pos.side or "long").lower()
        realized_pct = ((exit_p - entry) / entry * 100.0) if side == "long" and entry > 0 else (
            (entry - exit_p) / entry * 100.0 if entry > 0 else 0.0
        )
        tp_dist_pct = None
        if tp and entry > 0 and side == "long":
            tp_dist_pct = (tp - entry) / entry * 100.0
        learned = get_learned_max_tp_pct(db, port.id, symbol=pos.symbol, side=pos.side, percentile=70.0, min_trades=5)
        learned_cap_pct = learned * 100.0 if learned else None

        open_tr = db.scalar(
            select(Trade).where(Trade.position_id == pos.id, Trade.action == "open").order_by(Trade.id.asc())
        )
        je = None
        if open_tr:
            je = db.scalar(select(JournalEntry).where(JournalEntry.trade_id == open_tr.id))
        mfe = float(je.mfe_pct) if je and je.mfe_pct is not None else None
        mae = float(je.mae_pct) if je and je.mae_pct is not None else None

        pct_of_tp_captured = None
        if tp_dist_pct and tp_dist_pct > 1e-9:
            pct_of_tp_captured = round(min(2.0, realized_pct / tp_dist_pct), 4)

        mv = first_move.get(int(pos.id))
        move_meta: dict[str, Any] = {}
        if mv:
            n_with_move += 1
            tp_prog = mv.get("tp_distance_progress_pct")
            new_sl = mv.get("new_stop_loss")
            try:
                tp_pf = float(tp_prog) if tp_prog is not None else None
                ns = float(new_sl) if new_sl is not None else None
            except (TypeError, ValueError):
                tp_pf, ns = None, None
            if (
                side == "long"
                and tp_pf is not None
                and tp_pf < 50.0
                and ns is not None
                and entry > 0
                and ns >= entry * 0.998
            ):
                be_before_half += 1
            move_ts = _parse_ts(str(mv.get("_event_ts") or ""))
            if open_tr and open_tr.created_at and move_ts:
                ots = open_tr.created_at
                if ots.tzinfo is None:
                    ots = ots.replace(tzinfo=timezone.utc)
                secs_to_first.append((move_ts - ots).total_seconds())
            move_meta = {
                "first_move_sl_ts": mv.get("_event_ts"),
                "tp_distance_progress_pct_at_move": mv.get("tp_distance_progress_pct"),
                "new_sl_at_move": mv.get("new_stop_loss"),
            }

        out_rows.append(
            {
                "symbol": pos.symbol,
                "side": side,
                "closed_at": t.created_at.isoformat() if t.created_at else None,
                "entry": entry,
                "exit": exit_p,
                "realized_move_pct": round(realized_pct, 4),
                "tp_at_entry": tp,
                "tp_distance_pct": round(tp_dist_pct, 4) if tp_dist_pct is not None else None,
                "pct_of_theoretical_tp_captured": pct_of_tp_captured,
                "initial_sl": ini_sl,
                "final_sl_at_close": float(pos.stop_loss) if pos.stop_loss is not None else None,
                "journal_mfe_pct": mfe,
                "journal_mae_pct": mae,
                "learned_tp_cap_pct_70": round(learned_cap_pct, 4) if learned_cap_pct is not None else None,
                "exit_reason": getattr(je, "exit_reason", None) if je else None,
                **move_meta,
            }
        )

    ratio_be = round(be_before_half / n_with_move, 4) if n_with_move else None
    avg_sec = round(sum(secs_to_first) / len(secs_to_first), 1) if secs_to_first else None

    return {
        "portfolio": portfolio_name,
        "sample_size": len(out_rows),
        "rows": out_rows,
        "summary": {
            "mean_reversion_trades_with_logged_move_sl": n_with_move,
            "pct_moved_to_be_before_50pct_path_to_tp": ratio_be,
            "count_be_before_50pct_tp": be_before_half,
            "avg_seconds_entry_to_first_sl_move": avg_sec,
            "move_sl_events_in_log": len(move_events),
            "note": (
                "BE = new_sl >= entry×0.998 (long). tp_distance_progress_pct ghi tại lần MOVE_SL (proactive exit). "
                "Chỉ tính trên lệnh có ít nhất một move_sl log."
            ),
        },
    }
