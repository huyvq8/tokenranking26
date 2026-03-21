"""Đọc/ghi path cho dashboard_overrides.json — tách khỏi core.config để tránh vòng import và đảm bảo API ổn định."""
from __future__ import annotations

import json
from pathlib import Path

DASHBOARD_OVERRIDES_FILE = Path(__file__).resolve().parent.parent / "dashboard_overrides.json"


def load_dashboard_overrides() -> dict:
    if DASHBOARD_OVERRIDES_FILE.exists():
        try:
            raw = json.loads(DASHBOARD_OVERRIDES_FILE.read_text(encoding="utf-8"))
            return dict(raw) if isinstance(raw, dict) else {}
        except Exception:
            pass
    return {}
