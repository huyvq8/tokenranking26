"""
Run full pipeline: universe -> filter -> OHLCV fetch/cache -> features -> profile -> score -> watchlists -> DB -> export.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from engine.binance_universe_loader import load_binance_universe, SymbolInfo
from engine.universe_filter import filter_universe
from engine.opportunity_ranker import OpportunityRow, score_opportunity
from engine.watchlist_builder import build_watchlists, WatchlistEntry
from engine.candidate_selector import select_candidates
from engine.db_store import (
    connect,
    init_schema,
    upsert_symbol_row,
    upsert_ohlcv_rows,
    load_ohlcv,
    insert_scan,
    insert_opportunity_score,
    insert_watchlist_rows,
    default_db_path,
)
from engine.ohlcv_fetch import fetch_klines, fetch_all_funding_rates, sleep_rate_limit
from engine.structured_log import log_event
from engine.metadata_enricher import enrich_symbols_cmc, event_penalty_from_enrichment
from engine.intelligence_local import load_classification_config


def load_config() -> dict:
    p = Path(__file__).resolve().parent.parent / "config" / "opportunity_engine.v1.json"
    if not p.exists():
        return {}
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def run_pipeline(
    config: dict | None = None,
) -> tuple[list[OpportunityRow], dict[str, list[WatchlistEntry]], list[dict]]:
    """
    Returns (scored rows, watchlists, export candidates).
    """
    cfg = config or load_config()
    mode = cfg.get("universe_mode", "futures_only")
    weights = cfg.get("scoring_weights") or {
        "trendability": 0.35,
        "tradeability": 0.30,
        "setup_readiness": 0.35,
    }
    min_bars = int(cfg.get("min_ohlcv_bars", 100))
    tf = cfg.get("primary_ohlcv_timeframe", "1h")
    ohlcv_limit = int(cfg.get("ohlcv_limit", 500))
    max_fetch = int(cfg.get("max_symbols_for_ohlcv_scan", 250))
    fetch_mode = (cfg.get("ohlcv_fetch_mode") or "top_volume").strip().lower()
    class_cfg = load_classification_config()

    symbols = load_binance_universe(mode)
    log_event("BINANCE_UNIVERSE_LOADED", market=mode, raw_count=len(symbols))

    filtered = filter_universe(
        symbols,
        allowed_quote_assets=cfg.get("allowed_quote_assets", ["USDT"]),
        exclude_stablecoins=cfg.get("exclude_stablecoins", True),
        exclude_leveraged_tokens=cfg.get("exclude_leveraged_tokens", True),
        min_avg_daily_volume_usd=float(cfg.get("min_avg_daily_volume_usd", 500_000)),
        min_listing_days=int(cfg.get("min_listing_days", 0) or 0),
    )
    log_event("UNIVERSE_FILTERED", count=len(filtered), min_volume=cfg.get("min_avg_daily_volume_usd"))

    cmc_enrich: dict = {}
    if cfg.get("enable_cmc_enrich"):
        bases = list({s.base_asset for s in filtered})
        cmc_enrich = enrich_symbols_cmc(bases)

    funding: dict[str, float] = {}
    if cfg.get("fetch_funding", True):
        funding = fetch_all_funding_rates()

    db_path = cfg.get("db_path")
    conn = connect(db_path if db_path else None)
    init_schema(conn)

    for s in filtered:
        upsert_symbol_row(
            conn,
            s.symbol,
            s.market_type,
            s.base_asset,
            s.quote_asset,
            s.status,
            s.onboard_date_ms,
        )

    sorted_by_vol = sorted(filtered, key=lambda x: x.quote_volume_24h, reverse=True)
    if fetch_mode == "all_filtered":
        fetch_symbols = [x.symbol for x in sorted_by_vol]
    else:
        fetch_symbols = [x.symbol for x in sorted_by_vol[:max_fetch]]

    rate_sleep = float(cfg.get("ohlcv_request_delay_sec", 0.04))
    fetched = 0
    for sym in fetch_symbols:
        rows = fetch_klines(sym, interval=tf, limit=ohlcv_limit)
        if rows:
            upsert_ohlcv_rows(conn, sym, tf, rows)
            fetched += 1
        sleep_rate_limit(rate_sleep)
    conn.commit()
    log_event("OHLCV_PROFILE_BUILT", timeframe=tf, symbols_fetched=fetched, mode=fetch_mode)

    scored: list[OpportunityRow] = []
    rejected = 0
    for s in filtered:
        candles = load_ohlcv(conn, s.symbol, tf, limit=ohlcv_limit)
        if len(candles) < min_bars:
            log_event(
                "OPPORTUNITY_SCORED",
                symbol=s.symbol,
                market_type=s.market_type,
                skipped=True,
                rejection_reason="insufficient_ohlcv",
                bars=len(candles),
                min_required=min_bars,
            )
            rejected += 1
            continue
        enrich = cmc_enrich.get(s.base_asset.upper())
        ev_pen = event_penalty_from_enrichment(s.base_asset, enrich)
        row = score_opportunity(
            s,
            candles,
            weights=weights,
            event_penalty=ev_pen,
            funding_rate=funding.get(s.symbol),
            classification_cfg=class_cfg,
        )
        row.has_sufficient_ohlcv = True
        row.rejection_reason = None
        scored.append(row)

    if scored:
        finals = [r.final_score for r in scored]
        log_event(
            "OPPORTUNITY_SCORED",
            batch_size=len(scored),
            rejected_insufficient_bars=rejected,
            final_score_min=round(min(finals), 4),
            final_score_max=round(max(finals), 4),
        )
    else:
        log_event("OPPORTUNITY_SCORED", batch_size=0, rejected_insufficient_bars=rejected)

    log_event("TOKEN_PROFILE_BUILT", count=len(scored), rejected_insufficient_bars=rejected)

    if scored:
        dist = Counter(r.regime_detail for r in scored)
        log_event("REGIME_PROFILE_BUILT", distribution=dict(dist))

    top_n = int(cfg.get("top_n_per_watchlist", 20))
    watchlists = build_watchlists(scored, top_n=top_n)
    total_wl = sum(len(v) for v in watchlists.values())
    log_event("WATCHLIST_BUILT", total_entries=total_wl, lists=list(watchlists.keys()))

    max_cand = int(cfg.get("max_export_candidates", 40))
    candidates = select_candidates(watchlists, max_total=max_cand)
    for i, c in enumerate(candidates[:15]):
        log_event(
            "CANDIDATE_SELECTED",
            rank=i + 1,
            symbol=c["symbol"],
            score=c["score"],
            source_lists=c.get("source_lists"),
        )

    scan_time = datetime.now(timezone.utc).isoformat()
    scan_id = insert_scan(
        conn,
        {
            "scan_time": scan_time,
            "filtered": len(filtered),
            "scored": len(scored),
            "rejected_bars": rejected,
            "timeframe": tf,
        },
    )
    for r in scored:
        d = r.to_api_dict()
        insert_opportunity_score(conn, scan_id, d)
    for list_type, entries in watchlists.items():
        rows = []
        for e in entries:
            rows.append(
                {
                    "rank": e.rank,
                    "symbol": e.symbol,
                    "score": e.score,
                    "extra": {
                        "strategy": e.strategy,
                        "regime": e.regime,
                        "token_type": e.token_type,
                        "shortability": e.shortability,
                    },
                }
            )
        insert_watchlist_rows(conn, scan_id, list_type, rows)
    conn.commit()
    conn.close()

    rel_export = cfg.get("export_candidates_path") or "out/latest_candidates.json"
    export_path = _project_root() / rel_export
    export_path.parent.mkdir(parents=True, exist_ok=True)
    export_payload = {
        "scan_time": scan_time,
        "candidates": candidates,
        "watchlist_summary": {k: [e.symbol for e in v[:5]] for k, v in watchlists.items()},
    }
    export_path.write_text(json.dumps(export_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    csv_rel = cfg.get("export_watchlists_csv") or "out/watchlists_latest.csv"
    csv_path = _project_root() / csv_rel
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "scan_time",
                "list_type",
                "rank",
                "symbol",
                "base_asset",
                "score",
                "regime",
                "regime_detail",
                "recommended_strategy",
                "token_type",
                "shortability",
                "hedge_policy",
                "volume_24h",
                "change_24h_pct",
            ]
        )
        for list_type, entries in watchlists.items():
            for e in entries:
                w.writerow(
                    [
                        scan_time,
                        list_type,
                        e.rank,
                        e.symbol,
                        e.base_asset,
                        e.score,
                        e.regime,
                        e.regime_detail,
                        e.strategy,
                        e.token_type,
                        e.shortability,
                        e.hedge_policy,
                        e.volume_24h,
                        e.change_24h,
                    ]
                )

    return scored, watchlists, candidates
