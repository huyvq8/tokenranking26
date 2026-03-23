from __future__ import annotations

from core.observability.worker_config_alignment import build_worker_config_alignment_report


def test_worker_config_alignment_report_builds():
    rep = build_worker_config_alignment_report()
    assert rep.get("schema_version") == 1
    assert "verification" in rep
    v = rep["verification"]
    assert "alignment_ok" in v
    assert v.get("resolved_matches_recomputed_merge") is True
    assert v.get("base_loader_matches_recomputed_overlay") is True
    assert v.get("alignment_ok") is True
    assert len(rep.get("hashes_subset_resolved_16") or "") == 16
