from core.observability.gate_followup_outcomes import classify_followup_bucket
from core.observability.gate_scoring_models import compute_overblocking_phase2, compute_score_components
from core.observability.gate_tuning_engine import build_ranking


def test_compute_overblocking_phase2_doc_weights():
    pol = {
        "weights": {
            "w_block_share": 0.35,
            "w_stale_pressure": 0.2,
            "w_missed_opportunity": 0.3,
            "w_protective_value": 0.25,
        }
    }
    comp = compute_score_components(
        block_share=0.5,
        stale_pressure=1.0,
        missed_opportunity=0.6,
        protective_value=0.2,
    )
    s = compute_overblocking_phase2(comp, pol)
    expected = 0.35 * 0.5 + 0.2 * 1.0 + 0.3 * 0.6 - 0.25 * 0.2
    assert abs(s - round(expected, 4)) < 1e-6


def test_build_ranking_orders_by_phase2_score():
    impact = {
        "stale_candidate_warning_4h_active": False,
        "gates": [
            {"gate_code": "ENTRY_WEAK_BODY", "block_share": 0.05, "count_24h_or_window": 2},
            {"gate_code": "ENTRY_LOW_VOLUME_SPIKE", "block_share": 0.4, "count_24h_or_window": 40},
        ],
    }
    pol = {
        "weights": {
            "w_block_share": 0.35,
            "w_stale_pressure": 0.2,
            "w_missed_opportunity": 0.3,
            "w_protective_value": 0.25,
        }
    }
    fu = {
        "gates": {
            "ENTRY_WEAK_BODY": {
                "sample_size": 2,
                "followup_coverage": 0.5,
                "missed_opportunity_score": 0.9,
                "protective_value": 0.0,
            },
            "ENTRY_LOW_VOLUME_SPIKE": {
                "sample_size": 40,
                "followup_coverage": 0.1,
                "missed_opportunity_score": 0.0,
                "protective_value": 0.0,
            },
        }
    }
    r = build_ranking(impact, pol, followup_24=fu)
    assert r[0]["gate_code"] == "ENTRY_WEAK_BODY"
    assert r[0]["overblocking_score"] >= r[1]["overblocking_score"]


def test_classify_followup_bucket_long_favorable():
    assert (
        classify_followup_bucket(
            drift_signed=0.02,
            entry=100.0,
            stop_loss=95.0,
            take_profit=108.0,
            side="long",
        )
        == "missed_good"
    )


def test_classify_followup_bucket_long_adverse():
    assert (
        classify_followup_bucket(
            drift_signed=-0.03,
            entry=100.0,
            stop_loss=95.0,
            take_profit=108.0,
            side="long",
        )
        == "protected_bad"
    )
