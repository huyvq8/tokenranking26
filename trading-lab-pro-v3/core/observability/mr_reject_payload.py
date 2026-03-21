"""Helpers đọc payload reject MR — tách khỏi mr_capital_impact để tránh vòng import với mr_forward_replay."""
from __future__ import annotations

from typing import Any


def capital_snapshot_from_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Đọc snapshot do cycle ghi vào payload reject; None nếu log cũ."""
    if not isinstance(payload, dict):
        return None
    snap = payload.get("mr_reject_sizing_snapshot")
    if isinstance(snap, dict) and snap.get("mr_reject_sizing_snapshot_version") == 1:
        return snap
    return None
