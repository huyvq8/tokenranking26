"""Watchlist: symbols to watch. Persisted to storage/watchlist.txt."""
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WATCHLIST_FILE = ROOT / "storage" / "watchlist.txt"
DEFAULT_SYMBOLS = ["BTC", "ETH", "SOL"]


def get_watchlist() -> list[str]:
    if not WATCHLIST_FILE.exists():
        WATCHLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
        WATCHLIST_FILE.write_text(",".join(DEFAULT_SYMBOLS), encoding="utf-8")
        return DEFAULT_SYMBOLS.copy()
    raw = WATCHLIST_FILE.read_text(encoding="utf-8").strip()
    if not raw:
        return DEFAULT_SYMBOLS.copy()
    return [s.strip().upper() for s in raw.replace(",", " ").split() if s.strip()]


def set_watchlist(symbols: list[str]) -> None:
    WATCHLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
    WATCHLIST_FILE.write_text(",".join(s.strip().upper() for s in symbols if s.strip()), encoding="utf-8")


def _effective_from_universe_snapshot(snap: dict[str, Any]) -> dict[str, Any]:
    manual_watchlist = list(snap.get("manual_symbols") or [])
    dynamic_shortlist = list(snap.get("dynamic_symbols") or [])
    effective_watchlist = list(snap.get("execution_symbols") or [])
    details = snap.get("execution_details")
    if not isinstance(details, list):
        details = []
    try:
        from core.universe.config_load import load_universe_config

        warn = int(load_universe_config().get("max_snapshot_age_warn_seconds") or 600)
    except Exception:
        warn = 600
    ts = int(snap.get("updated_at_unix") or 0)
    age = max(0, int(time.time()) - ts) if ts else 999999
    return {
        "manual_watchlist": manual_watchlist,
        "dynamic_shortlist": dynamic_shortlist,
        "effective_watchlist": effective_watchlist,
        "manual_watchlist_count": len(manual_watchlist),
        "dynamic_shortlist_count": len(dynamic_shortlist),
        "effective_execution_watchlist_count": len(effective_watchlist),
        "universe_v9": True,
        "universe_degraded": bool(snap.get("degraded")),
        "universe_snapshot_updated_at": snap.get("updated_at_unix"),
        "universe_snapshot_stale": age > warn,
        "universe_snapshot_age_seconds": age,
        "universe_degraded_reasons": list(snap.get("degraded_reasons") or []),
        "execution_details": details,
    }


def _v9_snapshot_unusable_context(snap: dict[str, Any] | None, *, reason: str) -> dict[str, Any]:
    """Universe engine on but execution_symbols missing/empty — never fall back to watchlist.txt."""
    s = snap if isinstance(snap, dict) else {}
    manual_watchlist = list(s.get("manual_symbols") or [])
    dynamic_shortlist = list(s.get("dynamic_symbols") or [])
    details = s.get("execution_details")
    if not isinstance(details, list):
        details = []
    reasons = list(s.get("degraded_reasons") or [])
    if reason and reason not in reasons:
        reasons = [reason, *reasons]
    try:
        from core.universe.config_load import load_universe_config

        warn = int(load_universe_config().get("max_snapshot_age_warn_seconds") or 600)
    except Exception:
        warn = 600
    ts = int(s.get("updated_at_unix") or 0)
    age = max(0, int(time.time()) - ts) if ts else 999999
    return {
        "manual_watchlist": manual_watchlist,
        "dynamic_shortlist": dynamic_shortlist,
        "effective_watchlist": [],
        "manual_watchlist_count": len(manual_watchlist),
        "dynamic_shortlist_count": len(dynamic_shortlist),
        "effective_execution_watchlist_count": 0,
        "universe_v9": True,
        "universe_degraded": True,
        "universe_snapshot_updated_at": s.get("updated_at_unix"),
        "universe_snapshot_stale": age > warn,
        "universe_snapshot_age_seconds": age,
        "universe_degraded_reasons": reasons,
        "execution_details": details,
    }


def _legacy_effective_execution_watchlist() -> dict[str, Any]:
    manual_watchlist = get_watchlist()
    dynamic_shortlist: list[str] = []
    effective_watchlist = list(manual_watchlist)

    try:
        from core.config import settings, get_effective_single_strategy_mode
        from core.discovery.mr_scout import load_mr_opportunity_config, scan_mr_candidates

        single_mode = (get_effective_single_strategy_mode() or "").strip()
        if single_mode == "mean_reversion":
            mr_cfg = load_mr_opportunity_config()
            if bool(mr_cfg.get("dynamic_watchlist_when_mr_only", True)):
                rows = scan_mr_candidates(
                    cfg=mr_cfg,
                    available_cash=float(getattr(settings, "default_capital_usd", 1000.0) or 1000.0),
                    capital_usd_for_risk=float(getattr(settings, "default_capital_usd", 1000.0) or 1000.0),
                    risk_pct=float(getattr(settings, "default_risk_pct", 0.01) or 0.01),
                )
                dynamic_shortlist = [
                    str(r.get("symbol", "")).strip().upper()
                    for r in rows
                    if r.get("symbol")
                ]
                lim = int(mr_cfg.get("dynamic_watchlist_top_n", 6) or 6)
                dynamic_shortlist = dynamic_shortlist[: max(1, lim)]
                effective_watchlist = list(dict.fromkeys(manual_watchlist + dynamic_shortlist))
    except Exception:
        dynamic_shortlist = []
        effective_watchlist = list(manual_watchlist)

    return {
        "manual_watchlist": manual_watchlist,
        "dynamic_shortlist": dynamic_shortlist,
        "effective_watchlist": effective_watchlist,
        "manual_watchlist_count": len(manual_watchlist),
        "dynamic_shortlist_count": len(dynamic_shortlist),
        "effective_execution_watchlist_count": len(effective_watchlist),
        "universe_v9": False,
        "universe_degraded": False,
        "universe_snapshot_updated_at": None,
        "universe_snapshot_stale": False,
        "universe_snapshot_age_seconds": 0,
        "universe_degraded_reasons": [],
        "execution_details": [],
    }


def get_effective_execution_watchlist() -> dict[str, Any]:
    """
    Build the execution watchlist shared by worker + dashboard.

    Khi ``config/universe.active.json`` ``enabled: true``:
    luôn lấy symbol thực thi từ ``data/universe_snapshot.json`` (execution_symbols).
    Nếu snapshot thiếu hoặc ``execution_symbols`` rỗng → **không** fallback
    ``storage/watchlist.txt`` (effective_watchlist rỗng tới khi refresh snapshot).

    Returns:
      - manual_watchlist, dynamic_shortlist, effective_watchlist
      - counts
      - universe_v9, universe_degraded, execution_details (khi v9)
    """
    try:
        from core.universe.config_load import universe_engine_enabled
        from core.universe.service import read_universe_snapshot, snapshot_execution_ok

        if universe_engine_enabled():
            snap = read_universe_snapshot()
            if snapshot_execution_ok(snap):
                return _effective_from_universe_snapshot(snap)
            return _v9_snapshot_unusable_context(
                snap,
                reason="execution_symbols_empty_or_snapshot_unreadable",
            )
    except Exception:
        try:
            from core.universe.config_load import universe_engine_enabled

            if universe_engine_enabled():
                return _v9_snapshot_unusable_context(
                    None,
                    reason="read_universe_snapshot_failed",
                )
        except Exception:
            pass
    return _legacy_effective_execution_watchlist()
