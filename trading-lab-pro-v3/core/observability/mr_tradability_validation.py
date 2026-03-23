"""
Post-fix validation: MR tradable floor clamp + adaptive re-entry short cooldown.

Reads decision_log (entry_opened / entry_rejected) and joins closes from DB by open_trade_id.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.portfolio.models import Trade

_ROOT = Path(__file__).resolve().parent.parent.parent
_LOG_PATH = _ROOT / "data" / "decision_log.jsonl"

MR_ADAPTIVE_SHORT_COOLDOWN_REASON = "REENTRY_MR_ADAPTIVE_SHORT_COOLDOWN"
FAST_STOPOUT_SECONDS = 15 * 60

DEFAULT_GUARDRAILS: dict[str, Any] = {
    "clamp_usage_rate_warn": 0.35,
    "fast_stopout_rate_ratio_warn": 1.45,
    "min_closed_trades_for_fast_stop_compare": 8,
}

# Advisory recommendation policy (never auto-applied; see docs/v9/mr_tradability_decision_policy.md)
DEFAULT_RECOMMENDATION_THRESHOLDS: dict[str, Any] = {
    "min_opened_for_reco": 5,
    "min_closed_for_clamp_fs_compare": 8,
    "min_mr_closed_for_reco": 5,
    "clamp_usage_rate_suggest_defensive_mult": 0.30,
    "fast_stopout_ratio_not_worse_than_normal": 1.25,
    "mr_win_rate_vs_normal_max_gap": 0.12,
}


def load_decision_log_rows(log_path: Path | None = None) -> list[dict[str, Any]]:
    p = log_path or _LOG_PATH
    if not p.exists():
        return []
    try:
        raw = p.read_text(encoding="utf-8")
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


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


def _payload(row: dict[str, Any]) -> dict[str, Any]:
    pl = row.get("payload")
    return pl if isinstance(pl, dict) else {}


def _row_in_window(row: dict[str, Any], *, start: datetime, end: datetime) -> bool:
    t = _parse_ts(str(row.get("ts") or ""))
    if t is None:
        return False
    return start <= t <= end


def _is_mr_open(row: dict[str, Any], strategy_name: str) -> bool:
    if str(row.get("event") or "") != "entry_opened":
        return False
    return str(row.get("strategy_name") or "").strip() == strategy_name


def _open_has_clamp(pl: dict[str, Any]) -> bool:
    return bool(pl.get("tradable_floor_clamp_applied"))


def _open_has_mr_adaptive_short_cd(pl: dict[str, Any]) -> bool:
    if bool(pl.get("mr_adaptive_short_cooldown")):
        return True
    return str(pl.get("reentry_reason_code") or "").strip() == MR_ADAPTIVE_SHORT_COOLDOWN_REASON


def fetch_close_trade_for_open(db: Session, open_trade_id: int) -> Trade | None:
    op = db.scalar(select(Trade).where(Trade.id == int(open_trade_id), Trade.action == "open"))
    if not op or not op.position_id:
        return None
    return db.scalar(
        select(Trade)
        .where(
            Trade.position_id == int(op.position_id),
            Trade.action == "close",
        )
        .order_by(Trade.created_at.desc())
        .limit(1)
    )


def _close_metrics(
    db: Session,
    open_trade_id: int | None,
) -> dict[str, Any] | None:
    if open_trade_id is None:
        return None
    cl = fetch_close_trade_for_open(db, int(open_trade_id))
    if not cl:
        return None
    op = db.scalar(select(Trade).where(Trade.id == int(open_trade_id), Trade.action == "open"))
    if not op or not op.created_at or not cl.created_at:
        return None
    hold_s = max(0.0, (cl.created_at - op.created_at).total_seconds())
    pnl = float(cl.pnl_usd or 0)
    rr = cl.realized_r_multiple
    rr_f = float(rr) if rr is not None else None
    cs = (cl.close_source or "") or ""
    nt = (cl.note or "") or ""
    slish = "sl" in cs.lower() or "stop" in cs.lower() or "sl" in nt.lower() or "stop" in nt.lower()
    fast_stop = hold_s <= FAST_STOPOUT_SECONDS and slish and pnl < -1e-9
    return {
        "win": pnl > 1e-9,
        "pnl_usd": pnl,
        "realized_r": rr_f,
        "hold_seconds": hold_s,
        "fast_stopout_15m": bool(fast_stop),
    }


def _aggregate_closed(rows: list[dict[str, Any]], db: Session) -> dict[str, Any]:
    pnls: list[float] = []
    rs: list[float] = []
    holds: list[float] = []
    wins = 0
    fast = 0
    n_closed = 0
    for r in rows:
        pl = _payload(r)
        tid = pl.get("open_trade_id")
        if tid is None:
            continue
        m = _close_metrics(db, int(tid))
        if not m:
            continue
        n_closed += 1
        pnls.append(float(m["pnl_usd"]))
        if m["realized_r"] is not None:
            rs.append(float(m["realized_r"]))
        holds.append(float(m["hold_seconds"]))
        if m["win"]:
            wins += 1
        if m["fast_stopout_15m"]:
            fast += 1
    n = n_closed
    return {
        "n_opened_logged": len(rows),
        "n_closed": n_closed,
        "win_rate": (wins / n) if n else None,
        "avg_pnl_usd": (sum(pnls) / n) if n else None,
        "avg_realized_r": (sum(rs) / len(rs)) if rs else None,
        "fast_stopout_rate_15m": (fast / n) if n else None,
        "median_hold_seconds": float(statistics.median(holds)) if holds else None,
    }


def _compressor_attribution_for_window(
    rows: list[dict[str, Any]],
    *,
    strategy_name: str,
) -> dict[str, Any]:
    """Counts primary_compressor_stage / first_stage_below_tradable (sizing rejects) + clamp opens by FP hash."""
    primary: Counter[str] = Counter()
    first_below: Counter[str] = Counter()
    clamp_by_fp: Counter[str] = Counter()
    strat = (strategy_name or "").strip()
    for row in rows:
        if str(row.get("strategy_name") or "").strip() != strat:
            continue
        ev = str(row.get("event") or "")
        pl = _payload(row)
        if ev == "entry_rejected":
            st = pl.get("sizing_trace")
            if not isinstance(st, dict):
                st = {}
            sj = st.get("sizing_reject_classification")
            if not isinstance(sj, dict):
                sj = {}
            pc = sj.get("primary_compressor_stage") or pl.get("primary_compressor_stage")
            if pc:
                primary[str(pc)] += 1
            ch = st.get("post_sizing_modifier_chain")
            if isinstance(ch, dict):
                fb = ch.get("first_stage_below_tradable")
                if fb:
                    first_below[str(fb)] += 1
        elif ev == "entry_opened":
            if pl.get("tradable_floor_clamp_applied"):
                fpo = pl.get("mr_tradability_config_fingerprint")
                h = (
                    str(fpo.get("fingerprint_hash") or "unknown")
                    if isinstance(fpo, dict)
                    else "unknown"
                )
                clamp_by_fp[h] += 1

    def _top(c: Counter[str], n: int = 12) -> list[list[Any]]:
        return [[k, int(v)] for k, v in c.most_common(n)]

    return {
        "by_primary_compressor_stage": dict(primary),
        "by_first_stage_below_tradable": dict(first_below),
        "entry_opened_with_clamp_by_fingerprint_hash": dict(clamp_by_fp),
        "top_primary_compressor_stages": _top(primary),
        "top_first_stage_below_tradable": _top(first_below),
        "top_clamp_fingerprint_hashes": _top(clamp_by_fp, 8),
    }


def _scan_reject_below_tradable(rows: list[dict[str, Any]], *, strategy_name: str) -> dict[str, int]:
    after_ur = 0
    after_clamp = 0
    for row in rows:
        if str(row.get("event") or "") != "entry_rejected":
            continue
        if str(row.get("strategy_name") or "").strip() != strategy_name:
            continue
        pl = _payload(row)
        st = pl.get("sizing_trace")
        if not isinstance(st, dict):
            continue
        ch = st.get("post_sizing_modifier_chain")
        if not isinstance(ch, dict):
            continue
        try:
            em = float(ch.get("effective_min_trade_usd") or 0)
        except (TypeError, ValueError):
            continue
        if em <= 0:
            continue
        try:
            ur = float(ch.get("after_under_risk_usd") or 0)
            tc = float(ch.get("after_tradable_clamp_usd") or 0)
        except (TypeError, ValueError):
            continue
        if ur < em - 1e-9:
            after_ur += 1
        if tc < em - 1e-9:
            after_clamp += 1
    return {"below_tradable_after_under_risk_count": after_ur, "below_tradable_after_clamp_count": after_clamp}


def _guardrails(
    counters: dict[str, Any],
    cohorts: dict[str, dict[str, Any]],
    thresholds: dict[str, Any],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    thr = {**DEFAULT_GUARDRAILS, **thresholds}
    cr = float(counters.get("clamp_usage_rate") or 0)
    if cr > float(thr.get("clamp_usage_rate_warn") or 0.35):
        out.append({
            "level": "warn",
            "code": "CLAMP_USAGE_RATE_HIGH",
            "message": f"clamp_usage_rate={cr:.2%} exceeds warn={float(thr['clamp_usage_rate_warn']):.2%}",
        })
    norm = cohorts.get("normal_opened") or {}
    clamp_c = cohorts.get("opened_with_tradable_floor_clamp") or {}
    n_min = int(thr.get("min_closed_trades_for_fast_stop_compare") or 8)
    fs_n = norm.get("fast_stopout_rate_15m")
    fs_c = clamp_c.get("fast_stopout_rate_15m")
    n_cl = int(norm.get("n_closed") or 0)
    c_cl = int(clamp_c.get("n_closed") or 0)
    if (
        fs_n is not None
        and fs_c is not None
        and n_cl >= n_min
        and c_cl >= n_min
        and float(fs_n) > 1e-9
        and float(fs_c) >= float(fs_n) * float(thr.get("fast_stopout_rate_ratio_warn") or 1.45)
    ):
        out.append({
            "level": "warn",
            "code": "CLAMP_COHORT_FAST_STOPOUT_ELEVATED",
            "message": (
                f"clamp cohort fast_stopout_rate={float(fs_c):.2%} vs normal={float(fs_n):.2%} "
                f"(ratio warn > {float(thr['fast_stopout_rate_ratio_warn']):.2f})"
            ),
        })
    return out


def build_window_recommendation(
    *,
    counters: dict[str, Any],
    cohorts: dict[str, dict[str, Any]],
    guardrails: list[dict[str, Any]],
    reco_thresholds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Advisory-only next-step hints from validation metrics.

    Returns keys: status (healthy|watch|warning), reasons, suggested_next_config_moves, advisory_only (True).
    """
    thr = {**DEFAULT_RECOMMENDATION_THRESHOLDS, **(reco_thresholds or {})}
    reasons: list[str] = []
    moves: list[dict[str, Any]] = []
    status = "healthy"

    n_open = int(counters.get("opened_count") or 0)
    min_open = int(thr.get("min_opened_for_reco") or 5)
    if n_open < min_open:
        return {
            "status": "watch",
            "reasons": [
                f"Chưa đủ mẫu: {n_open} entry_opened mean_reversion trong cửa sổ "
                f"(khuyến nghị ≥ {min_open} sau paper 24–72h trước khi chỉnh config)."
            ],
            "suggested_next_config_moves": [],
            "advisory_only": True,
        }

    codes = {str(g.get("code") or "") for g in guardrails}
    norm = cohorts.get("normal_opened") or {}
    clamp_c = cohorts.get("opened_with_tradable_floor_clamp") or {}
    mr_c = cohorts.get("opened_with_mr_adaptive_short_cooldown") or {}

    n_min_fs = int(thr.get("min_closed_for_clamp_fs_compare") or 8)
    fs_ratio_ok = float(thr.get("fast_stopout_ratio_not_worse_than_normal") or 1.25)
    cr = float(counters.get("clamp_usage_rate") or 0)
    cr_suggest = float(thr.get("clamp_usage_rate_suggest_defensive_mult") or 0.30)

    fast_stop_elevated = "CLAMP_COHORT_FAST_STOPOUT_ELEVATED" in codes
    clamp_usage_high = "CLAMP_USAGE_RATE_HIGH" in codes

    if fast_stop_elevated:
        status = "warning"
        reasons.append(
            "Cohort clamp có fast_stopout (15m) cao hơn normal đáng kể — ưu tiên siết điều kiện clamp, "
            "không tăng risk multiplier để ‘che’ triệu chứng."
        )
        moves.append({
            "action": "tighten_tradable_floor_clamp_eligibility",
            "detail": (
                "Ví dụ: bật/tăng require_signal_at_or_above_bot_edge_min, hoặc tạm tắt clamp và chỉnh "
                "DEFENSIVE.risk_multiplier sau khi có mẫu mới. Chỉ sửa tay config — không auto-apply."
            ),
            "config_touch": ["config/profit.active.json → sizing.tradable_floor_clamp_when_viable"],
        })

    if (
        cr > cr_suggest
        and not fast_stop_elevated
        and int(norm.get("n_closed") or 0) >= n_min_fs
        and int(clamp_c.get("n_closed") or 0) >= n_min_fs
    ):
        fs_n = norm.get("fast_stopout_rate_15m")
        fs_c = clamp_c.get("fast_stopout_rate_15m")
        if fs_n is not None and fs_c is not None:
            fn = float(fs_n)
            fc = float(fs_c)
            baseline = max(fn, 1e-9)
            if fc <= baseline * fs_ratio_ok:
                if status == "healthy":
                    status = "watch"
                reasons.append(
                    f"clamp_usage_rate={cr:.1%} cao (>{cr_suggest:.0%}) nhưng fast_stopout clamp không xấu hơn "
                    f"normal đáng kể (clamp {fc:.1%} vs normal {fn:.1%}, ngưỡng tỷ lệ {fs_ratio_ok:.2f}×)."
                )
                moves.append({
                    "action": "consider_slight_increase_defensive_risk_multiplier",
                    "detail": (
                        "Ưu tiên tăng nhẹ modes.DEFENSIVE.risk_multiplier (+0.02–0.05) trong "
                        "bot_edge_modes.v1.json để giảm phụ thuộc clamp; chỉnh tay, theo dõi 24–48h."
                    ),
                    "config_touch": ["config/bot_edge_modes.v1.json → modes.DEFENSIVE.risk_multiplier"],
                })
    elif cr > cr_suggest and not fast_stop_elevated:
        if status == "healthy":
            status = "watch"
        reasons.append(
            "clamp_usage_rate tương đối cao nhưng chưa đủ lệnh đóng để so sánh fast_stopout clamp vs normal "
            f"(cần ≥{n_min_fs} closed mỗi cohort)."
        )

    if clamp_usage_high and not fast_stop_elevated and not any(
        m.get("action") == "consider_slight_increase_defensive_risk_multiplier" for m in moves
    ):
        if status == "healthy":
            status = "watch"
        reasons.append(
            f"clamp_usage_rate vượt ngưỡng cảnh báo ({float(DEFAULT_GUARDRAILS.get('clamp_usage_rate_warn', 0.35)):.0%}) — "
            "multiplier nền (DEFENSIVE) có thể vẫn chặt; xem xét tăng nhẹ risk_mult sau khi đủ mẫu đóng và FS ổn."
        )

    min_mr = int(thr.get("min_mr_closed_for_reco") or 5)
    mr_n_closed = int(mr_c.get("n_closed") or 0)
    if mr_n_closed >= min_mr:
        wr_m = mr_c.get("win_rate")
        wr_n = norm.get("win_rate")
        gap = float(thr.get("mr_win_rate_vs_normal_max_gap") or 0.12)
        neutral_or_good = True
        if wr_m is not None and wr_n is not None and float(wr_m) < float(wr_n) - gap:
            neutral_or_good = False
        if neutral_or_good:
            reasons.append(
                "Cohort MR adaptive short-cooldown: win_rate không kém normal quá xa (hoặc thiếu baseline để so) — "
                "có thể giữ policy hoặc nới nhẹ cooldown sau thêm mẫu."
            )
            moves.append({
                "action": "keep_or_slightly_relax_mr_adaptive_cooldown",
                "detail": (
                    "Nếu paper 48–72h ổn: thử giảm nhẹ mean_reversion_adaptive.target_cooldown_seconds "
                    "(sau DEFENSIVE mult). Không hạ min_signal_score lúc này. Chỉnh tay."
                ),
                "config_touch": ["config/adaptive_reentry.v1.json → mean_reversion_adaptive"],
            })
        else:
            if status == "healthy":
                status = "watch"
            reasons.append(
                "Cohort MR adaptive short-cooldown kém hơn normal rõ về win_rate — giữ cooldown hiện tại, thu thêm mẫu."
            )

    if not reasons:
        reasons.append(
            "Không có rule recommendation đặc biệt; tiếp tục paper và theo dõi cohort clamp / MR adaptive."
        )

    if fast_stop_elevated:
        moves = [
            m
            for m in moves
            if m.get("action") != "consider_slight_increase_defensive_risk_multiplier"
        ]
        moves = [
            m
            for m in moves
            if m.get("action") != "keep_or_slightly_relax_mr_adaptive_cooldown"
        ]
        reasons.append(
            "Đã gỡ đề xuất tăng DEFENSIVE.risk_multiplier và nới MR cooldown vì fast_stopout cohort clamp đang xấu hơn normal."
        )

    return {
        "status": status,
        "reasons": reasons,
        "suggested_next_config_moves": moves,
        "advisory_only": True,
    }


def summarize_overall_validation_status(windows: dict[str, Any]) -> dict[str, Any]:
    """Pick worst status across windows (warning > watch > healthy); prefer 7d then 24h."""
    order = {"healthy": 0, "watch": 1, "warning": 2}
    pick: tuple[int, str, dict[str, Any]] | None = None
    for key in ("7d", "24h"):
        w = windows.get(key)
        if not isinstance(w, dict):
            continue
        rec = w.get("recommendation")
        if not isinstance(rec, dict):
            continue
        st = str(rec.get("status") or "healthy")
        rank = order.get(st, 0)
        if pick is None or rank > pick[0]:
            pick = (rank, key, rec)
    if pick is None:
        for key, w in sorted(windows.items()):
            if not isinstance(w, dict):
                continue
            rec = w.get("recommendation")
            if not isinstance(rec, dict):
                continue
            st = str(rec.get("status") or "healthy")
            rank = order.get(st, 0)
            if pick is None or rank > pick[0]:
                pick = (rank, key, rec)
    if pick is None:
        return {
            "status": "watch",
            "source_window": None,
            "reasons": ["No recommendation blocks in report."],
            "suggested_next_config_moves": [],
            "advisory_only": True,
        }
    return {
        "status": pick[2].get("status"),
        "source_window": pick[1],
        "reasons": pick[2].get("reasons") or [],
        "suggested_next_config_moves": pick[2].get("suggested_next_config_moves") or [],
        "advisory_only": True,
    }


def build_mr_tradability_validation_report(
    db: Session,
    *,
    portfolio_name: str = "Paper Portfolio",
    hours_list: tuple[float, ...] = (24.0, 168.0),
    log_path: Path | None = None,
    strategy_name: str = "mean_reversion",
    guardrail_thresholds: dict[str, Any] | None = None,
    recommendation_thresholds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build validation report for each window in ``hours_list`` (e.g. 24h, 7d).

    Cohorts (mutually exclusive for opened rows): clamp > mr_adaptive > normal.
    """
    thr = guardrail_thresholds or {}

    rows = load_decision_log_rows(log_path)
    end = datetime.now(timezone.utc)
    windows: dict[str, Any] = {}

    cfg_fp: dict[str, Any] | None = None
    try:
        from core.observability.mr_tradability_config_fingerprint import (
            build_mr_tradability_config_fingerprint_for_report,
        )

        cfg_fp = build_mr_tradability_config_fingerprint_for_report(
            db, portfolio_name=portfolio_name, brain_market_state=None
        )
    except Exception:
        cfg_fp = None

    for hours in hours_list:
        key = f"{int(hours)}h" if hours < 72 else f"{int(hours / 24)}d"
        start = end - timedelta(hours=float(hours))
        wrows = [r for r in rows if _row_in_window(r, start=start, end=end)]
        opens = [r for r in wrows if _is_mr_open(r, strategy_name)]

        def _pl(r: dict[str, Any]) -> dict[str, Any]:
            return _payload(r)

        cohort_rows = {
            "normal_opened": [
                r
                for r in opens
                if not _open_has_clamp(_pl(r)) and not _open_has_mr_adaptive_short_cd(_pl(r))
            ],
            "opened_with_tradable_floor_clamp": [r for r in opens if _open_has_clamp(_pl(r))],
            "opened_with_mr_adaptive_short_cooldown": [
                r for r in opens if _open_has_mr_adaptive_short_cd(_pl(r))
            ],
        }

        cohort_metrics = {name: _aggregate_closed(lst, db) for name, lst in cohort_rows.items()}

        n_open = len(opens)
        n_clamp = len(cohort_rows["opened_with_tradable_floor_clamp"])
        n_mr = len(cohort_rows["opened_with_mr_adaptive_short_cooldown"])
        reject_counts = _scan_reject_below_tradable(wrows, strategy_name=strategy_name)

        counters = {
            "opened_count": n_open,
            "clamp_usage_count": n_clamp,
            "clamp_usage_rate": (n_clamp / n_open) if n_open else 0.0,
            "reentry_short_cooldown_count": n_mr,
            **reject_counts,
        }

        guardrails = _guardrails(counters, cohort_metrics, thr)
        recommendation = build_window_recommendation(
            counters=counters,
            cohorts=cohort_metrics,
            guardrails=guardrails,
            reco_thresholds=recommendation_thresholds,
        )
        compressor_attribution = _compressor_attribution_for_window(wrows, strategy_name=strategy_name)

        windows[key] = {
            "hours": float(hours),
            "cohorts": cohort_metrics,
            "counters": counters,
            "guardrails": guardrails,
            "recommendation": recommendation,
            "compressor_attribution": compressor_attribution,
        }

    overall = summarize_overall_validation_status(windows)
    return {
        "strategy_name": strategy_name,
        "portfolio_name": portfolio_name,
        "generated_at_utc": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config_fingerprint": cfg_fp,
        "windows": windows,
        "guardrail_thresholds": {**DEFAULT_GUARDRAILS, **thr},
        "recommendation_thresholds": {
            **DEFAULT_RECOMMENDATION_THRESHOLDS,
            **(recommendation_thresholds or {}),
        },
        "overall_recommendation": overall,
        "cohort_note": (
            "normal_opened = no tradable_floor_clamp_applied and no MR adaptive short-cooldown flag / reason. "
            "Clamp and MR-adaptive cohorts may overlap the same trade (counted in both)."
        ),
    }
