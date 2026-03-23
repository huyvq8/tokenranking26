"""System v10 — kiến trúc scanner/execution/risk; bật bằng config/system_v10.v1.json."""

from core.system_v10.config import is_system_v10_enabled, load_system_v10_config
from core.system_v10.gate_taxonomy import v10_attribution_for_reason_code
from core.system_v10.scan_snapshot import read_system_v10_scan_snapshot

__all__ = [
    "is_system_v10_enabled",
    "load_system_v10_config",
    "read_system_v10_scan_snapshot",
    "v10_attribution_for_reason_code",
]
