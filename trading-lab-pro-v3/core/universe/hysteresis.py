"""Giữ dynamic ổn định: entry/exit rank + sticky hold (Phase 3)."""
from __future__ import annotations

import json
from typing import Any

from core.universe.paths import UNIVERSE_STICKY_STATE_PATH


def load_sticky_state() -> dict[str, Any]:
    if not UNIVERSE_STICKY_STATE_PATH.exists():
        return {"version": 1, "refresh_seq": 0, "symbols": {}}
    try:
        raw = json.loads(UNIVERSE_STICKY_STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw.setdefault("version", 1)
            raw.setdefault("refresh_seq", 0)
            raw.setdefault("symbols", {})
            return raw
    except Exception:
        pass
    return {"version": 1, "refresh_seq": 0, "symbols": {}}


def save_sticky_state(state: dict[str, Any]) -> None:
    UNIVERSE_STICKY_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = UNIVERSE_STICKY_STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(UNIVERSE_STICKY_STATE_PATH)


def _is_dynamic_execution_slot(symbol: str, prev_details_by_symbol: dict[str, Any]) -> bool:
    d = prev_details_by_symbol.get(symbol)
    if not d or d.get("pinned"):
        return False
    src = str(d.get("source") or "")
    return "dynamic" in src or src == "both"


def stabilize_dynamic_ranked(
    ranked_bases: list[str],
    prev_snap: dict[str, Any] | None,
    cfg: dict[str, Any],
    sticky_in: dict[str, Any],
) -> tuple[list[str], dict[str, Any]]:
    """
    ``ranked_bases``: thứ tự mới theo score (1 = tốt nhất).

    Trả về danh sách symbol dynamic sau hysteresis + state mới (chưa ghi file).
    """
    refresh_seq = int(sticky_in.get("refresh_seq", 0)) + 1
    sym_meta: dict[str, Any] = dict(sticky_in.get("symbols") or {})
    rank_of = {b: i + 1 for i, b in enumerate(ranked_bases)}
    entry_t = max(1, int(cfg.get("entry_rank_threshold", 10)))
    exit_t = max(entry_t, int(cfg.get("exit_rank_threshold", 15)))
    sticky_n = max(0, int(cfg.get("sticky_hold_refreshes", 3)))

    prev_exec = list((prev_snap or {}).get("execution_symbols") or [])
    prev_details_list = (prev_snap or {}).get("execution_details") or []
    prev_details = {d.get("symbol"): d for d in prev_details_list if isinstance(d, dict) and d.get("symbol")}

    prev_dynamic: list[str] = []
    for s in prev_exec:
        if _is_dynamic_execution_slot(s, prev_details):
            prev_dynamic.append(s)

    retained: list[str] = []
    for s in prev_dynamic:
        r = rank_of.get(s, 999)
        meta = sym_meta.get(s) or {}
        first = int(meta.get("first_seen_refresh", refresh_seq))
        hold_age = refresh_seq - first
        weak = r > exit_t
        if weak and hold_age >= sticky_n:
            continue
        retained.append(s)

    new_syms: list[str] = []
    for s in ranked_bases:
        if s in retained:
            continue
        if rank_of.get(s, 999) <= entry_t:
            new_syms.append(s)

    out = list(dict.fromkeys(retained + new_syms))

    for s in out:
        if s not in sym_meta:
            sym_meta[s] = {"first_seen_refresh": refresh_seq}

    sticky_out = {"version": 1, "refresh_seq": refresh_seq, "symbols": sym_meta}
    return out, sticky_out
