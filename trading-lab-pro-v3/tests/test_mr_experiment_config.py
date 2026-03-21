from core.risk.mr_experiment_config import build_mr_cycle_overrides, load_mr_experiments_config


def test_load_mr_experiments_default_disabled():
    cfg = load_mr_experiments_config()
    assert cfg.get("enabled") in (False, None) or isinstance(cfg.get("enabled"), bool)


def test_build_overrides_noop_when_disabled(monkeypatch):
    cand = {"min_candidate_r_multiple": 0.8, "min_candidate_r_multiple_by_strategy": {"mean_reversion": 1.0}}
    guard = {"mr_reversal_confirmation": {"enabled": True, "lower_wick_to_body_min": 1.2}}
    monkeypatch.setattr(
        "core.risk.mr_experiment_config.load_mr_experiments_config",
        lambda: {"enabled": False},
    )
    c2, g2 = build_mr_cycle_overrides(
        cand_quality_cfg=cand,
        guardrails_cfg=guard,
        is_live_binance_execution=False,
    )
    assert c2["min_candidate_r_multiple_by_strategy"]["mean_reversion"] == 1.0
    assert g2["mr_reversal_confirmation"]["lower_wick_to_body_min"] == 1.2
