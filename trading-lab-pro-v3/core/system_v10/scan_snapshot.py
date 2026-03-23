"""System v10 — scan snapshot: market view (all-strategy) tách khỏi execution scope; chỉ ghi khi v10 enabled."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from core.system_v10.config import is_system_v10_enabled, load_system_v10_config
from core.universe.strategy_fit import STRATEGIES, build_strategy_shortlists, rank_symbols_by_best_score

_ROOT = Path(__file__).resolve().parent.parent.parent


def _snapshot_path() -> Path:
    cfg = load_system_v10_config()
    scanner = cfg.get("scanner") if isinstance(cfg.get("scanner"), dict) else {}
    rel = str(scanner.get("persist_scan_snapshot_path") or "data/system_v10_scan_snapshot.json")
    p = Path(rel)
    if not p.is_absolute():
        p = _ROOT / p
    return p


def symbol_union_from_shortlists(shortlists: dict[str, Any] | None) -> set[str]:
    u: set[str] = set()
    if not isinstance(shortlists, dict):
        return u
    for _k, syms in shortlists.items():
        if not isinstance(syms, list):
            continue
        for s in syms:
            su = str(s).strip().upper()
            if su:
                u.add(su)
    return u


def compute_scanner_execution_symbol_diff(
    *,
    all_strategy_shortlists: dict[str, list[str]],
    execution_scoped_shortlists: dict[str, list[str]],
    execution_symbols: list[str],
) -> dict[str, Any]:
    um = symbol_union_from_shortlists(all_strategy_shortlists)
    ue = symbol_union_from_shortlists(execution_scoped_shortlists)
    ex = {str(s).strip().upper() for s in execution_symbols if str(s).strip()}
    return {
        "union_market_shortlists_n": len(um),
        "union_execution_scoped_shortlists_n": len(ue),
        "execution_symbols_n": len(ex),
        "only_in_market_shortlist_union": sorted(um - ue),
        "only_in_execution_scoped_shortlist_union": sorted(ue - um),
        "in_market_union_not_in_execution_symbols": sorted(um - ex),
        "in_execution_symbols_not_in_market_union": sorted(ex - um),
    }


def market_scored_rows_for_v10(
    *,
    single_mode: str | None,
    scored_rows: list[dict[str, Any]],
    scored_rows_all_strategies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Chọn rows market all-strategy (đồng bộ Phase 2) — Phase 3 ranking dùng chung."""
    if not is_system_v10_enabled():
        return []
    scfg = load_system_v10_config().get("scanner") or {}
    if not bool(scfg.get("phase2_all_strategy_market_view", True)):
        return []
    if single_mode:
        if not scored_rows_all_strategies:
            return []
        return list(scored_rows_all_strategies)
    return list(scored_rows)


def build_phase2_market_view_kwargs(
    *,
    cfg: dict[str, Any],
    single_mode: str | None,
    scored_rows: list[dict[str, Any]],
    scored_rows_all_strategies: list[dict[str, Any]],
    execution_strategy_shortlists: dict[str, list[str]],
    thresholds: dict[str, float],
) -> dict[str, Any]:
    """
    Trả kwargs cho maybe_write_system_v10_scan_snapshot.
    Rỗng nếu v10 tắt hoặc phase2 tắt hoặc không có scored rows.
    """
    if not is_system_v10_enabled():
        return {}
    rows_m = market_scored_rows_for_v10(
        single_mode=single_mode,
        scored_rows=scored_rows,
        scored_rows_all_strategies=scored_rows_all_strategies,
    )
    if not rows_m:
        return {}
    per_strat = dict(cfg.get("dynamic_shortlist_per_strategy") or {})
    market_ssl = build_strategy_shortlists(rows_m, per_strat, thresholds, None)
    market_ranked = rank_symbols_by_best_score(rows_m, None)
    return {
        "market_strategy_shortlists": market_ssl,
        "market_ranked_symbols": market_ranked,
        "execution_strategy_shortlists": dict(execution_strategy_shortlists),
    }


def maybe_write_system_v10_scan_snapshot(
    universe_snap: dict[str, Any],
    *,
    market_strategy_shortlists: dict[str, list[str]] | None = None,
    market_ranked_symbols: list[str] | None = None,
    execution_strategy_shortlists: dict[str, list[str]] | None = None,
    ranked_opportunities: dict[str, Any] | None = None,
) -> bool:
    """
    Ghi snapshot. Phase 2: all_strategy_shortlists = market view (full STRATEGIES);
    execution_scoped_shortlists = shortlist theo runtime single_mode (như universe snapshot).
    """
    if not is_system_v10_enabled():
        return False
    if not isinstance(universe_snap, dict):
        return False
    summ = universe_snap.get("universe_summary") if isinstance(universe_snap.get("universe_summary"), dict) else {}
    uni_ssl = universe_snap.get("strategy_shortlists") or {}
    if not isinstance(uni_ssl, dict):
        uni_ssl = {}

    exec_ssl = execution_strategy_shortlists if execution_strategy_shortlists is not None else uni_ssl
    market_ssl = market_strategy_shortlists if market_strategy_shortlists is not None else uni_ssl

    exec_syms = list(universe_snap.get("execution_symbols") or [])
    diff = compute_scanner_execution_symbol_diff(
        all_strategy_shortlists=market_ssl,
        execution_scoped_shortlists=exec_ssl,
        execution_symbols=exec_syms,
    )

    now = int(time.time())
    src_ts = universe_snap.get("updated_at_unix")
    age_sec = None
    try:
        if src_ts is not None:
            age_sec = max(0, now - int(src_ts))
    except Exception:
        age_sec = None

    _has_rank = bool(ranked_opportunities and isinstance(ranked_opportunities, dict))
    _snap_ver = 3 if _has_rank else 2
    _schema_ph = 3 if _has_rank else 2

    _scanner: dict[str, Any] = {
        "schema_phase": _schema_ph,
        "comment": "all_strategy_* = market view đầy đủ strategy; execution_scoped_* = giống universe snapshot khi single_mode",
        "all_strategy_shortlists": market_ssl,
        "shortlist_by_strategy": market_ssl,
        "execution_scoped_shortlists": exec_ssl,
        "universe_snapshot_strategy_shortlists": uni_ssl,
        "market_ranked_top_symbols": list(market_ranked_symbols or [])[:50],
        "eligible_liquidity_count": summ.get("eligible_liquidity_count"),
        "pre_rank_pool_size": summ.get("pre_rank_pool_size"),
        "scored_symbols_n": summ.get("scored_symbols_n"),
        "deep_scan_1h_n": summ.get("deep_scan_1h_n"),
        "deep_scan_15m_n": summ.get("deep_scan_15m_n"),
        "dynamic_candidates_passing_any_strategy_n": summ.get("dynamic_candidates_passing_any_strategy_n"),
        "runtime_strategy_scope_mode": summ.get("runtime_strategy_scope_mode"),
        "single_strategy_mode_active": summ.get("single_strategy_mode_active"),
        "strategies_in_market_view": list(STRATEGIES),
        "symbol_set_diff": diff,
        "excluded_samples": universe_snap.get("excluded_samples") or [],
    }
    if _has_rank:
        _scanner["ranked_opportunities"] = ranked_opportunities

    out: dict[str, Any] = {
        "version": _snap_ver,
        "written_at_unix": now,
        "source_universe_updated_at_unix": src_ts,
        "freshness": {
            "age_seconds_snapshot_vs_universe_ts": age_sec,
            "comment": "written_at − universe updated_at_unix (cùng refresh batch → thường nhỏ)",
        },
        "scanner": _scanner,
        "execution_scope": {
            "comment": "Symbol merge cho cycle — logic v9 không đổi",
            "execution_symbols": exec_syms,
            "manual_symbols": list(universe_snap.get("manual_symbols") or []),
            "dynamic_symbols": list(universe_snap.get("dynamic_symbols") or []),
            "execution_details": universe_snap.get("execution_details") or [],
        },
    }
    path = _snapshot_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(out, indent=2), encoding="utf-8")
    tmp.replace(path)
    return True


def read_system_v10_scan_snapshot(path: Path | None = None) -> dict[str, Any] | None:
    p = path or _snapshot_path()
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None
