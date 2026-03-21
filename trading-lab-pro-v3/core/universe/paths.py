"""Đường dẫn snapshot / overrides — single source of truth (v9 Phase 1)."""
from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
UNIVERSE_SNAPSHOT_PATH = _ROOT / "data" / "universe_snapshot.json"
MANUAL_WATCHLIST_OVERRIDES_PATH = _ROOT / "data" / "manual_watchlist_overrides.json"
UNIVERSE_STICKY_STATE_PATH = _ROOT / "data" / "universe_sticky_state.json"
UNIVERSE_RATE_STATE_PATH = _ROOT / "data" / "universe_rate_state.json"
UNIVERSE_ACCEPTANCE_EVENTS_PATH = _ROOT / "data" / "universe_acceptance_events.jsonl"
UNIVERSE_CONFIG_PATH = _ROOT / "config" / "universe.active.json"
LEGACY_WATCHLIST_PATH = _ROOT / "storage" / "watchlist.txt"
CORRELATION_SECTORS_PATH = _ROOT / "config" / "correlation_sectors.v1.json"
