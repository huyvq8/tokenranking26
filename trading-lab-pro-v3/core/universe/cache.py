"""TTL cache in-process cho exchangeInfo và bulk ticker (discovery layer)."""
from __future__ import annotations

import time
from typing import Any


class UniverseTTLCache:
    def __init__(self) -> None:
        self._ex: tuple[float, Any] | None = None
        self._tick: tuple[float, Any] | None = None

    def get_exchange_info(self, ttl: float) -> Any | None:
        if self._ex is None:
            return None
        exp, data = self._ex
        if time.monotonic() > exp:
            return None
        return data

    def set_exchange_info(self, data: Any, ttl: float) -> None:
        self._ex = (time.monotonic() + ttl, data)

    def get_ticker_bulk(self, ttl: float) -> Any | None:
        if self._tick is None:
            return None
        exp, data = self._tick
        if time.monotonic() > exp:
            return None
        return data

    def set_ticker_bulk(self, data: Any, ttl: float) -> None:
        self._tick = (time.monotonic() + ttl, data)


universe_cache = UniverseTTLCache()
