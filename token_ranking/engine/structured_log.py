"""
Structured events (spec §15).
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

_logger = logging.getLogger("token_ranking")
if not _logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(h)
    _logger.setLevel(logging.INFO)


def log_event(event: str, **fields: Any) -> None:
    payload = {"event": event, "ts": time.time(), **fields}
    _logger.info(json.dumps(payload, ensure_ascii=False, default=str))
