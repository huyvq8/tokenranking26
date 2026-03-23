"""
So sánh cấu hình file trên disk vs cấu hình hiệu lực mà Worker/Dashboard dùng (load_profit_config_resolved).

- Verify: merge overlay + profile MR khớp với loader chính thức.
- Hash tóm tắt các khối quan trọng (volatility, pre_brain, combo) để đối chiếu nhanh.
Read-only; không ghi file.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_PROFIT_ACTIVE = _PROJECT_ROOT / "config" / "profit.active.json"
_MR_PROFILES = _PROJECT_ROOT / "config" / "mr_guardrail_profiles.v1.json"
_EXEC_POLICY = _PROJECT_ROOT / "config" / "execution_policy.v1.json"
_SYSTEM_V10 = _PROJECT_ROOT / "config" / "system_v10.v1.json"


def _canonical_json_hash(obj: Any) -> str:
    s = json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def _file_meta(p: Path) -> dict[str, Any]:
    try:
        rel = str(p.relative_to(_PROJECT_ROOT))
    except ValueError:
        rel = str(p)
    out: dict[str, Any] = {"path": rel}
    if not p.exists():
        out["exists"] = False
        return out
    try:
        st = p.stat()
        out["exists"] = True
        out["size_bytes"] = int(st.st_size)
        out["mtime_unix"] = int(st.st_mtime)
    except OSError:
        out["exists"] = False
    return out


def _recompute_resolved_from_base() -> tuple[dict[str, Any], dict[str, Any]]:
    """(base_after_overlay, resolved_after_profile) — mirror profit_config_resolve logic."""
    from core.experiments.merge_config import deep_merge
    from core.profit.volatility_guard import load_profit_config

    base = load_profit_config()
    profile = str(base.get("entry_guardrail_profile") or "").strip()
    if not profile:
        profile = str(os.environ.get("ENTRY_GUARDRAIL_PROFILE") or "").strip()
    if not profile or not _MR_PROFILES.exists():
        return base, dict(base)

    try:
        profiles = json.loads(_MR_PROFILES.read_text(encoding="utf-8"))
        patch = profiles.get(profile)
        if not isinstance(patch, dict):
            return base, dict(base)
        resolved = deep_merge(base, patch)
        return base, resolved
    except Exception:
        return base, dict(base)


def _subset_for_compare(cfg: dict[str, Any]) -> dict[str, Any]:
    """Các khối user hay chỉnh — dùng để diff/hash."""
    return {
        "volatility_guard": cfg.get("volatility_guard") or {},
        "pre_brain_tradability_guard": ((cfg.get("sizing") or {}).get("pre_brain_tradability_guard") or {}),
        "combo_performance": cfg.get("combo_performance") or {},
        "entry_guardrail_profile": cfg.get("entry_guardrail_profile"),
    }


def _env_relevant() -> dict[str, str]:
    keys = (
        "PROFIT_ACTIVE_OVERLAY",
        "ENTRY_GUARDRAIL_PROFILE",
        "EDGE_EXPERIMENT",
        "EDGE_SESSION",
        "ENTRY_TIMING_CONFIG",
        "ENTRY_CONTEXT_GATES_CONFIG",
    )
    return {k: (os.environ.get(k) or "").strip() for k in keys}


def build_worker_config_alignment_report() -> dict[str, Any]:
    """
    Gọi được từ Worker, dashboard script, hoặc CLI — không cần DB.

    Trả về:
      - file metadata + env
      - hash subset từ load_profit_config_resolved()
      - verification: recomputed resolved == official loader
      - raw_disk_hash: profit.active.json nội dung (không overlay) để biết file đã đổi chưa
    """
    from core.experiments.paths import experiment_labels, resolved_profit_overlay_path
    from core.profit.profit_config_resolve import load_profit_config_resolved

    official = load_profit_config_resolved()
    base_re, resolved_re = _recompute_resolved_from_base()

    from core.profit.volatility_guard import load_profit_config

    base_loader = load_profit_config()
    verified_base = json.dumps(base_loader, sort_keys=True, default=str) == json.dumps(
        base_re, sort_keys=True, default=str
    )
    verified_resolved = json.dumps(official, sort_keys=True, default=str) == json.dumps(
        resolved_re, sort_keys=True, default=str
    )

    raw_disk_hash: str | None = None
    if _PROFIT_ACTIVE.exists():
        try:
            raw_disk_hash = hashlib.sha256(_PROFIT_ACTIVE.read_bytes()).hexdigest()[:16]
        except OSError:
            raw_disk_hash = None

    sub_off = _subset_for_compare(official)
    overlay_path = resolved_profit_overlay_path()

    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_unix": int(__import__("time").time()),
        "files": {
            "profit_active": _file_meta(_PROFIT_ACTIVE),
            "profit_active_raw_sha256_16": raw_disk_hash,
            "mr_guardrail_profiles": _file_meta(_MR_PROFILES),
            "profit_overlay": _file_meta(overlay_path) if overlay_path else {"path": "", "exists": False},
            "execution_policy_v1": _file_meta(_EXEC_POLICY),
            "system_v10_v1": _file_meta(_SYSTEM_V10),
        },
        "experiment_labels": experiment_labels(),
        "env_relevant": _env_relevant(),
        "profit_resolved_subset": sub_off,
        "hashes_subset_resolved_16": _canonical_json_hash(sub_off),
        "verification": {
            "resolved_matches_recomputed_merge": verified_resolved,
            "base_loader_matches_recomputed_overlay": verified_base,
            "alignment_ok": bool(verified_resolved and verified_base),
        },
        "note": (
            "Dashboard và Worker cùng gọi load_profit_config_resolved() trong cùng process env. "
            "Nếu alignment_ok=false, có lỗi merge hoặc code path; "
            "nếu hai process khác PROFIT_ACTIVE_OVERLAY/ENTRY_GUARDRAIL_PROFILE thì hash sẽ khác."
        ),
    }
    return report


__all__ = ["build_worker_config_alignment_report"]
