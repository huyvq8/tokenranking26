"""Đọc sự kiện cụ thể từ decision_log.jsonl (MOVE_SL, ...)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_LOG = _ROOT / "data" / "decision_log.jsonl"


def iter_decision_log_rows(
    *,
    log_path: Path | None = None,
    events: set[str] | None = None,
) -> Iterator[dict[str, Any]]:
    p = log_path or _DEFAULT_LOG
    if not p.exists():
        return
    try:
        raw = p.read_text(encoding="utf-8")
    except Exception:
        return
    ev_f = {e.strip() for e in events} if events else None
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        ev = str(row.get("event") or "").strip()
        if ev_f is not None and ev not in ev_f:
            continue
        yield row


def load_move_sl_events(
    log_path: Path | None = None,
    *,
    strategy_name: str | None = "mean_reversion",
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in iter_decision_log_rows(log_path=log_path, events={"move_sl"}):
        if strategy_name is not None and str(row.get("strategy_name") or "").strip() != strategy_name:
            continue
        out.append(row)
    return out
