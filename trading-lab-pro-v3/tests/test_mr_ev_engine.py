from core.observability.mr_ev_engine import build_mr_ev_summary


def test_ev_summary_strict_excludes_timeout_by_default():
    rows = [
        {
            "reason_code": "CANDIDATE_LOW_PLANNED_R",
            "forward_outcome": "missed_tp_first",
            "regime": "balanced",
            "planned_r_multiple": 0.8,
            "realized_r_multiple": 1.0,
            "realized_r_conservative": 1.0,
            "max_favorable_excursion_r": 1.0,
            "max_adverse_excursion_r": 0.2,
        },
        {
            "reason_code": "CANDIDATE_LOW_PLANNED_R",
            "forward_outcome": "neither",
            "regime": "balanced",
            "planned_r_multiple": 0.7,
            "realized_r_multiple": 0.1,
            "realized_r_conservative": 0.1,
            "max_favorable_excursion_r": 0.5,
            "max_adverse_excursion_r": 0.1,
        },
    ]
    s0 = build_mr_ev_summary(rows, include_timeout_mark_to_market=False, min_sample=1)
    g0 = s0["global"]["strict"]
    assert g0["sample_size"] == 1
    assert g0["expected_r_if_taken"] == 1.0

    s1 = build_mr_ev_summary(rows, include_timeout_mark_to_market=True, min_sample=1)
    g1 = s1["global"]["strict"]
    assert g1["sample_size"] == 2
    assert abs((g1["expected_r_if_taken"] or 0) - 0.55) < 1e-5


def test_ev_conservative_ambiguous_zero():
    rows = [
        {
            "reason_code": "MR_NO_REVERSAL_CONFIRMATION",
            "forward_outcome": "ambiguous_same_bar",
            "regime": "risk_off",
            "realized_r_multiple": None,
            "realized_r_conservative": 0.0,
            "max_favorable_excursion_r": 0.3,
            "max_adverse_excursion_r": 0.3,
        },
    ]
    s = build_mr_ev_summary(rows, min_sample=1)
    c = s["global"]["conservative"]
    assert c["sample_size"] == 1
    assert c["expected_r_if_taken"] == 0.0
    st = s["global"]["strict"]
    assert st["sample_size"] == 0
