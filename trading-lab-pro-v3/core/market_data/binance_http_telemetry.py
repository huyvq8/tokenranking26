"""HTTP 429 + header weight cho Binance — Phase 4.5 (áp lực API thực)."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

_lock = threading.Lock()

# Toàn process (mọi request Binance qua record)
_global: dict[str, Any] = {
    "total_429": 0,
    "last_429_unix": None,
    "last_retry_after": None,
    "weight_1m_last": None,
    "weight_1m_max_ever": None,
    "total_responses": 0,
}

# Một “tick” universe refresh (begin → … → consume)
_per_tick: dict[str, Any] | None = None


def binance_http_tick_begin() -> None:
    """Bắt đầu cửa sổ đo cho một lần refresh universe (gọi trước bulk + klines discovery)."""
    global _per_tick
    with _lock:
        if isinstance(_per_tick, dict):
            logger.warning("binance_http_tick_begin: discard leaked tick (previous refresh did not consume)")
        _per_tick = {
            "started_unix": time.time(),
            "had_429": False,
            "count_429": 0,
            "last_retry_after": None,
            "weight_1m_last": None,
            "weight_1m_max_seen": None,
            "response_count": 0,
        }


def _parse_used_weight_1m(headers: Any) -> int | None:
    if headers is None:
        return None
    try:
        for k, v in headers.items():
            if str(k).lower() == "x-mbx-used-weight-1m":
                return int(str(v).strip())
    except Exception:
        return None
    return None


def record_binance_http_response(response: Any) -> None:
    """
    Gọi sau mỗi response httpx tới Binance (fapi/api).
    An toàn nếu không trong tick: chỉ cập nhật global.
    """
    global _per_tick
    headers = getattr(response, "headers", None)
    try:
        sc = int(getattr(response, "status_code", 0) or 0)
    except Exception:
        sc = 0

    w = _parse_used_weight_1m(headers)
    ra = None
    if headers:
        ra = headers.get("Retry-After") or headers.get("retry-after")

    with _lock:
        _global["total_responses"] = int(_global.get("total_responses") or 0) + 1
        if w is not None:
            _global["weight_1m_last"] = w
            prev_m = _global.get("weight_1m_max_ever")
            if prev_m is None or w > int(prev_m):
                _global["weight_1m_max_ever"] = w

        if sc == 429:
            _global["total_429"] = int(_global.get("total_429") or 0) + 1
            _global["last_429_unix"] = time.time()
            if ra is not None:
                _global["last_retry_after"] = ra

        tick = _per_tick
        if isinstance(tick, dict):
            tick["response_count"] = int(tick.get("response_count") or 0) + 1
            if w is not None:
                tick["weight_1m_last"] = w
                prev = tick.get("weight_1m_max_seen")
                if prev is None or w > int(prev):
                    tick["weight_1m_max_seen"] = w
            if sc == 429:
                tick["had_429"] = True
                tick["count_429"] = int(tick.get("count_429") or 0) + 1
                if ra is not None:
                    tick["last_retry_after"] = ra


def consume_binance_http_tick() -> dict[str, Any]:
    """Đọc và đóng tick universe; nếu chưa begin → dict rỗng."""
    global _per_tick
    with _lock:
        if not isinstance(_per_tick, dict):
            return {}
        tick = dict(_per_tick)
        _per_tick = None
    tick["tick_duration_sec"] = round(time.time() - float(tick.get("started_unix") or time.time()), 3)
    return tick


def get_binance_http_global_snapshot() -> dict[str, Any]:
    """Cho dashboard / debug (không reset)."""
    with _lock:
        return dict(_global)
