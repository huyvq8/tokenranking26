"""Refresh snapshot (atomic write) + đọc snapshot — full pipeline Phase 1–4."""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from core.universe.eligibility import is_eligible_volume
from core.universe.binance_universe_loader import (
    fetch_futures_24hr_tickers_bulk,
    fetch_futures_exchange_info,
    index_tickers_by_base,
    perpetual_usdt_base_symbols,
)
from core.universe.config_load import load_universe_config
from core.universe.diversity import diversify_ordered_bases, load_base_to_sector
from core.universe.feature_builder import build_features_from_klines
from core.universe.hysteresis import load_sticky_state, save_sticky_state, stabilize_dynamic_ranked
from core.universe.paths import UNIVERSE_SNAPSHOT_PATH
from core.universe.pre_rank import pre_rank_bases
from core.universe.rate_budget import (
    deep_scan_cap,
    load_rate_state,
    update_rate_state_after_refresh,
)
from core.universe.strategy_fit import (
    build_strategy_shortlists,
    rank_symbols_by_best_score,
    score_symbol_all,
    STRATEGIES,
)
from core.universe.watchlist_manager import load_manual_entries, merge_execution_symbols

logger = logging.getLogger(__name__)


def atomic_write_json(path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    tmp.replace(path)


def read_universe_snapshot() -> dict[str, Any] | None:
    if not UNIVERSE_SNAPSHOT_PATH.exists():
        return None
    try:
        data = json.loads(UNIVERSE_SNAPSHOT_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def snapshot_execution_ok(snap: dict[str, Any] | None) -> bool:
    if not snap:
        return False
    xs = snap.get("execution_symbols")
    return isinstance(xs, list) and len(xs) > 0


def _degraded_fallback_snapshot(cfg: dict[str, Any], reasons: list[str]) -> dict[str, Any]:
    max_exec = max(1, int(cfg.get("max_execution_watchlist") or 20))
    manual_entries = load_manual_entries()
    symbols = [e.symbol for e in manual_entries][:max_exec]
    details = [
        {
            "symbol": s,
            "source": "manual",
            "pinned": True,
            "reason_codes": ["degraded_fallback"],
            "quote_volume_24h": 0.0,
            "last_price": 0.0,
            "price_change_percent_24h": 0.0,
        }
        for s in symbols
    ]
    return {
        "version": 2,
        "updated_at_unix": int(time.time()),
        "degraded": True,
        "degraded_reasons": reasons,
        "execution_symbols": symbols,
        "manual_symbols": symbols,
        "dynamic_symbols": [],
        "execution_details": details,
        "universe_summary": {"eligible_liquidity_count": 0, "degrade_level": 0},
        "strategy_shortlists": {},
        "excluded_samples": [],
        "rate_budget": {},
    }


def _single_strategy_mode() -> str | None:
    try:
        from core.config import get_effective_single_strategy_mode

        m = (get_effective_single_strategy_mode() or "").strip()
        return m if m else None
    except Exception:
        return None


def _enrich_details(
    details: list[dict[str, Any]],
    score_by_symbol: dict[str, dict[str, Any]],
) -> None:
    for d in details:
        s = d.get("symbol")
        if not s or s not in score_by_symbol:
            continue
        b = score_by_symbol[s]
        d["fit_score"] = round(float(b.get("best_score", 0)), 4)
        d["primary_strategy"] = b.get("best_strategy") or ""
        ps = d["primary_strategy"]
        reasons = (b.get("reasons") or {}).get(ps) or []
        d["strategy_reason_codes"] = list(reasons)


def _finalize_universe_refresh(
    cfg: dict[str, Any],
    snap: dict[str, Any],
    rate_state: Any,
    klines_fetched: int,
    kline_fail: int,
    had_429_so_far: bool,
    single_mode: str | None,
    scored_rows: list[dict[str, Any]],
    v10_scan_extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from core.market_data.binance_http_telemetry import (
        consume_binance_http_tick,
        get_binance_http_global_snapshot,
    )
    from core.universe.acceptance_metrics import append_universe_refresh_event

    http_tick = consume_binance_http_tick()
    had_429 = had_429_so_far or bool(http_tick.get("had_429"))
    fail_frac = (kline_fail / klines_fetched) if klines_fetched else 0.0
    update_rate_state_after_refresh(
        cfg,
        rate_state,
        klines_fetched=klines_fetched,
        had_429=had_429,
        kline_fail_fraction=fail_frac,
    )
    passing_n = sum(1 for r in scored_rows if any(r.get("pass_threshold", {}).values()))
    if single_mode:
        filt = sum(1 for r in scored_rows if not r.get("pass_threshold", {}).get(single_mode, False))
    else:
        filt = 0
    strat_n = 1 if single_mode else len(STRATEGIES)
    snap["http_telemetry"] = {
        "binance_tick_window": http_tick,
        "binance_global": get_binance_http_global_snapshot(),
    }
    us = snap.setdefault("universe_summary", {})
    us["kline_fail_fraction"] = round(fail_frac, 3)
    dl = load_rate_state().degrade_level
    us.update(
        {
            "runtime_strategy_scope_mode": single_mode or "all",
            "single_strategy_mode_active": bool(single_mode),
            "dynamic_candidates_filtered_by_scope_count": filt,
            "strategies_evaluated_count": strat_n,
            "dynamic_candidates_passing_any_strategy_n": passing_n,
            "degrade_level": dl,
        }
    )
    rb = snap.get("rate_budget")
    if isinstance(rb, dict):
        rb["degrade_level"] = dl
    atomic_write_json(UNIVERSE_SNAPSHOT_PATH, snap)
    if bool(cfg.get("acceptance_events_enabled", True)):
        try:
            append_universe_refresh_event(snap)
        except Exception:
            logger.exception("universe acceptance append failed")
    try:
        from core.system_v10.scan_snapshot import maybe_write_system_v10_scan_snapshot

        _vx = dict(v10_scan_extras or {})
        maybe_write_system_v10_scan_snapshot(snap, **_vx)
    except Exception:
        logger.exception("system_v10 scan snapshot write failed")
    return snap


def refresh_universe_snapshot() -> dict[str, Any]:
    cfg = load_universe_config()
    if not cfg.get("enabled"):
        return {}

    from core.market_data.binance_http_telemetry import binance_http_tick_begin

    binance_http_tick_begin()

    ex_ttl = float(cfg.get("exchange_info_ttl_seconds") or 1800)
    tk_ttl = float(cfg.get("ticker_bulk_ttl_seconds") or 120)
    reasons: list[str] = []
    degraded = False
    had_429_so_far = False
    kline_fail = 0
    klines_fetched = 0

    rate_state = load_rate_state()
    max_1h, max_15m, skip_15m = deep_scan_cap(cfg, rate_state)
    sticky_state = load_sticky_state()
    prev_snap = read_universe_snapshot()

    perpetual: set[str] = set()
    try:
        ex = fetch_futures_exchange_info(ex_ttl)
        perpetual = perpetual_usdt_base_symbols(ex)
    except Exception as e:
        degraded = True
        reasons.append(f"exchange_info:{e!r}")
        logger.exception("universe: exchangeInfo failed")

    tickers: list[dict[str, Any]] = []
    try:
        tickers = fetch_futures_24hr_tickers_bulk(tk_ttl)
    except Exception as e:
        degraded = True
        reasons.append(f"ticker_bulk:{e!r}")
        logger.exception("universe: ticker bulk failed")

    ticker_by = index_tickers_by_base(tickers, perpetual) if perpetual else {}

    if not perpetual:
        degraded = True
        if not any("exchange_info" in r for r in reasons):
            reasons.append("empty_perpetual_universe")

    if not ticker_by and tickers and perpetual:
        degraded = True
        reasons.append("ticker_index_empty")

    min_vol = float(cfg.get("min_volume_24h_usd") or 0)
    deny = list(cfg.get("symbol_denylist") or [])
    max_pre = int(cfg.get("max_pre_rank_symbols") or 50)
    pre_pool = pre_rank_bases(
        ticker_by,
        min_vol,
        deny,
        max_pre,
        use_abs_move_boost=bool(cfg.get("pre_rank_use_abs_move_boost", True)),
    )

    eligible_count = sum(
        1 for b in ticker_by if is_eligible_volume(b, ticker_by, min_vol, deny)
    )

    score_by_symbol: dict[str, dict[str, Any]] = {}
    scored_rows: list[dict[str, Any]] = []
    scored_rows_all_strategies: list[dict[str, Any]] = []
    excluded_samples: list[dict[str, Any]] = []

    dynamic_on = bool(cfg.get("dynamic_shortlist_enabled", True))
    single_mode = _single_strategy_mode()
    thresholds = dict(cfg.get("strategy_score_thresholds") or {})
    try:
        from core.system_v10.config import is_system_v10_enabled, load_system_v10_config

        _v10_phase2_rows = (
            bool(is_system_v10_enabled())
            and bool((load_system_v10_config().get("scanner") or {}).get("phase2_all_strategy_market_view", True))
            and bool(single_mode)
        )
    except Exception:
        _v10_phase2_rows = False

    if dynamic_on and max_1h > 0 and ticker_by:
        from core.market_data.client import BinanceClient, get_klines_1h

        deep_targets = pre_pool[:max_1h]
        brk_top = deep_targets[:max_15m] if max_15m > 0 and not skip_15m else []
        _bc = BinanceClient()

        for base in deep_targets:
            row = ticker_by.get(base) or {}
            try:
                k1 = get_klines_1h(base, limit=30)
                klines_fetched += 1
            except Exception:
                k1 = []
                kline_fail += 1
            if not k1:
                excluded_samples.append(
                    {"symbol": base, "reason_codes": ["KLINES_1H_EMPTY_OR_FAILED"]}
                )
                continue

            k15 = None
            if base in brk_top:
                try:
                    k15 = _bc.get_klines(base, interval="15m", limit=48)
                    klines_fetched += 1
                except Exception:
                    k15 = []
                    kline_fail += 1

            feat = build_features_from_klines(k1, k15)
            bundle_exec = score_symbol_all(row, feat, thresholds, single_mode)
            score_by_symbol[base] = bundle_exec
            scored_rows.append(
                {
                    "symbol": base,
                    "scores": bundle_exec["scores"],
                    "best_score": bundle_exec["best_score"],
                    "best_strategy": bundle_exec["best_strategy"],
                    "reasons": bundle_exec["reasons"],
                    "pass_threshold": bundle_exec["pass_threshold"],
                }
            )
            if _v10_phase2_rows:
                bundle_market = score_symbol_all(row, feat, thresholds, None)
                scored_rows_all_strategies.append(
                    {
                        "symbol": base,
                        "scores": bundle_market["scores"],
                        "best_score": bundle_market["best_score"],
                        "best_strategy": bundle_market["best_strategy"],
                        "reasons": bundle_market["reasons"],
                        "pass_threshold": bundle_market["pass_threshold"],
                    }
                )

        for base in pre_pool[max_1h : max_1h + 25]:
            excluded_samples.append(
                {"symbol": base, "reason_codes": ["SKIPPED_DEEP_SCAN_BUDGET"]}
            )

        for row in scored_rows:
            if not any(row.get("pass_threshold", {}).values()):
                excluded_samples.append(
                    {
                        "symbol": row["symbol"],
                        "reason_codes": ["NO_STRATEGY_SCORE_ABOVE_THRESHOLD"],
                    }
                )
    elif dynamic_on and max_1h <= 0:
        reasons.append("deep_scan_disabled_by_rate_budget")
        degraded = True
        for base in pre_pool[:30]:
            excluded_samples.append(
                {"symbol": base, "reason_codes": ["DEEP_SCAN_SKIPPED_DEGRADE"]}
            )

    if scored_rows:
        ranked = rank_symbols_by_best_score(scored_rows, single_mode)
        per_strat = dict(cfg.get("dynamic_shortlist_per_strategy") or {})
        strategy_shortlists = build_strategy_shortlists(
            scored_rows, per_strat, thresholds, single_mode
        )
    else:
        ranked = list(pre_pool)
        strategy_shortlists = {k: [] for k in STRATEGIES}

    if bool(cfg.get("diversity_enabled", True)):
        sector_map = load_base_to_sector()
        cap = int(cfg.get("diversity_max_per_sector") or 4)
        ranked = diversify_ordered_bases(ranked, sector_map, cap)

    if dynamic_on and scored_rows:
        dynamic_ranked, sticky_next = stabilize_dynamic_ranked(
            ranked, prev_snap, cfg, sticky_state
        )
        save_sticky_state(sticky_next)
    else:
        dynamic_ranked = ranked

    manual_entries = load_manual_entries()
    exec_syms, manual_res, dyn_used, details = merge_execution_symbols(
        cfg, perpetual, ticker_by, manual_entries, dynamic_ranked=dynamic_ranked
    )

    _enrich_details(details, score_by_symbol)

    try:
        from core.system_v10.opportunity_ranking import (
            build_phase3_ranked_opportunities_bundle,
            maybe_apply_ranking_to_execution_symbols,
        )
        from core.system_v10.scan_snapshot import build_phase2_market_view_kwargs

        _v10_extras = build_phase2_market_view_kwargs(
            cfg=cfg,
            single_mode=single_mode,
            scored_rows=scored_rows,
            scored_rows_all_strategies=scored_rows_all_strategies,
            execution_strategy_shortlists=strategy_shortlists,
            thresholds=thresholds,
        )
        _p3 = build_phase3_ranked_opportunities_bundle(
            cfg_universe=cfg,
            single_mode=single_mode,
            scored_rows=scored_rows,
            scored_rows_all_strategies=scored_rows_all_strategies,
            thresholds=thresholds,
            execution_symbols=list(exec_syms),
        )
        if _p3:
            _v10_extras = {**_v10_extras, **_p3}
            exec_syms, _v10_rank_meta = maybe_apply_ranking_to_execution_symbols(list(exec_syms), _p3)
            if _v10_rank_meta.get("applied"):
                details = {**(details or {}), "v10_apply_opportunity_ranking": _v10_rank_meta}
    except Exception:
        logger.exception("build_phase2_or_phase3_v10_extras")
        _v10_extras = {}

    if not exec_syms:
        degraded = True
        reasons.append("merge_yielded_empty")
        snap = _degraded_fallback_snapshot(cfg, reasons)
        snap["universe_summary"].update(
            {
                "eligible_liquidity_count": eligible_count,
                "pre_rank_pool_size": len(pre_pool),
                "deep_scan_1h_n": min(max_1h, len(pre_pool)),
                "deep_scan_15m_n": min(max_15m, len(pre_pool)) if not skip_15m else 0,
                "scored_symbols_n": len(scored_rows),
                "perpetual_symbols_count": len(perpetual),
                "ticker_rows_indexed": len(ticker_by),
                "klines_fetched": klines_fetched,
            }
        )
        snap["rate_budget"] = {
            "degrade_level": load_rate_state().degrade_level,
            "max_deep_scan_1h": max_1h,
            "max_deep_scan_15m": max_15m,
            "skip_15m": skip_15m,
        }
        return _finalize_universe_refresh(
            cfg,
            snap,
            rate_state,
            klines_fetched,
            kline_fail,
            had_429_so_far,
            single_mode,
            scored_rows,
            v10_scan_extras=_v10_extras,
        )

    fail_frac = (kline_fail / klines_fetched) if klines_fetched else 0.0
    dl_now = load_rate_state().degrade_level
    universe_summary = {
        "perpetual_symbols_count": len(perpetual),
        "ticker_rows_indexed": len(ticker_by),
        "eligible_liquidity_count": eligible_count,
        "pre_rank_pool_size": len(pre_pool),
        "deep_scan_1h_n": min(max_1h, len(pre_pool)),
        "deep_scan_15m_n": min(max_15m, len(pre_pool)) if not skip_15m else 0,
        "scored_symbols_n": len(scored_rows),
        "degrade_level": dl_now,
        "klines_fetched": klines_fetched,
        "kline_fail_fraction": round(fail_frac, 3),
    }

    snap = {
        "version": 2,
        "updated_at_unix": int(time.time()),
        "degraded": degraded,
        "degraded_reasons": reasons if degraded else [],
        "execution_symbols": exec_syms,
        "manual_symbols": manual_res,
        "dynamic_symbols": dyn_used,
        "execution_details": details,
        "universe_summary": universe_summary,
        "strategy_shortlists": strategy_shortlists,
        "excluded_samples": excluded_samples[:40],
        "rate_budget": {
            "degrade_level": dl_now,
            "max_deep_scan_1h": max_1h,
            "max_deep_scan_15m": max_15m,
            "skip_15m": skip_15m,
        },
    }
    return _finalize_universe_refresh(
        cfg,
        snap,
        rate_state,
        klines_fetched,
        kline_fail,
        had_429_so_far,
        single_mode,
        scored_rows,
        v10_scan_extras=_v10_extras,
    )


def refresh_universe_if_enabled() -> dict[str, Any]:
    cfg = load_universe_config()
    if not cfg.get("enabled"):
        return {}
    return refresh_universe_snapshot()
