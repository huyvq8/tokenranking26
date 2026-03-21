"""Giới hạn concentration theo sector (Phase 4) — đọc correlation_sectors.v1.json."""
from __future__ import annotations

import json
from typing import Any

from core.universe.paths import CORRELATION_SECTORS_PATH


def load_base_to_sector() -> dict[str, str]:
    if not CORRELATION_SECTORS_PATH.exists():
        return {}
    try:
        raw = json.loads(CORRELATION_SECTORS_PATH.read_text(encoding="utf-8"))
        m = raw.get("base_to_sector") if isinstance(raw, dict) else None
        if isinstance(m, dict):
            return {str(k).strip().upper(): str(v).strip().lower() for k, v in m.items()}
    except Exception:
        pass
    return {}


def diversify_ordered_bases(
    ordered_bases: list[str],
    base_to_sector: dict[str, str],
    max_per_sector: int,
) -> list[str]:
    """Giữ thứ tự ưu tiên: lần lượt thêm nếu sector chưa đầy."""
    if max_per_sector <= 0:
        return list(ordered_bases)
    counts: dict[str, int] = {}
    out: list[str] = []
    for s in ordered_bases:
        sec = base_to_sector.get(s, "_unknown")
        if counts.get(sec, 0) >= max_per_sector:
            continue
        counts[sec] = counts.get(sec, 0) + 1
        out.append(s)
    # append remainder that were skipped? Spec: cap concentration — skipped symbols drop from ranked list
    return out
