from __future__ import annotations

import json
from pathlib import Path

from core.system_v10.config import is_system_v10_enabled, load_system_v10_config


def test_default_enabled_false(tmp_path: Path):
    fake = tmp_path / "system_v10.v1.json"
    fake.write_text(json.dumps({"version": 1, "enabled": False}), encoding="utf-8")
    cfg = load_system_v10_config(fake)
    assert cfg.get("enabled") is False
    assert is_system_v10_enabled(fake) is False


def test_enabled_true(tmp_path: Path):
    fake = tmp_path / "system_v10.v1.json"
    fake.write_text(json.dumps({"version": 1, "enabled": True}), encoding="utf-8")
    assert is_system_v10_enabled(fake) is True


def test_merge_nested(tmp_path: Path):
    fake = tmp_path / "system_v10.v1.json"
    fake.write_text(
        json.dumps({"enabled": False, "learning": {"advisory_only": False}}),
        encoding="utf-8",
    )
    cfg = load_system_v10_config(fake)
    assert cfg["learning"]["advisory_only"] is False
