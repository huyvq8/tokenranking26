"""Per-cycle MR tradability config fingerprint for decision_log (entry_opened / entry_rejected)."""
from __future__ import annotations

from typing import Any

# Worker is single-threaded per process; module global is enough to avoid stale FP between cycles.
_current_mr_config_fingerprint: dict[str, Any] | None = None


def set_mr_tradability_config_fingerprint(fp: dict[str, Any] | None) -> None:
    global _current_mr_config_fingerprint
    _current_mr_config_fingerprint = fp


def clear_mr_tradability_config_fingerprint() -> None:
    global _current_mr_config_fingerprint
    _current_mr_config_fingerprint = None


def get_mr_tradability_config_fingerprint() -> dict[str, Any] | None:
    return _current_mr_config_fingerprint
