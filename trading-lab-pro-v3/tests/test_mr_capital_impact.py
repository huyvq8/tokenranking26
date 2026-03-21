from core.observability.mr_capital_impact import build_mr_capital_impact_summary
from core.observability.mr_reject_payload import capital_snapshot_from_payload


def test_capital_snapshot_from_payload():
    assert capital_snapshot_from_payload(None) is None
    assert capital_snapshot_from_payload({}) is None
    snap = {"mr_reject_sizing_snapshot_version": 1, "risk_fraction_if_taken": 0.03}
    assert capital_snapshot_from_payload({"mr_reject_sizing_snapshot": snap}) == snap


def test_build_capital_impact_summary():
    rows = [
        {
            "reason_code": "CANDIDATE_LOW_PLANNED_R",
            "forward_outcome": "missed_tp_first",
            "regime": "balanced",
            "realized_r_multiple": 1.0,
            "realized_r_conservative": 1.0,
            "capital_snapshot": {"mr_reject_sizing_snapshot_version": 1, "risk_fraction_if_taken": 0.02},
        },
        {
            "reason_code": "CANDIDATE_LOW_PLANNED_R",
            "forward_outcome": "stopped_first",
            "regime": "balanced",
            "realized_r_multiple": -1.0,
            "realized_r_conservative": -1.0,
            "capital_snapshot": {"mr_reject_sizing_snapshot_version": 1, "risk_fraction_if_taken": 0.02},
        },
    ]
    s = build_mr_capital_impact_summary(rows, min_sample=1)
    g = s["global"]["strict"]
    assert g["sample_size_with_sizing"] == 2
    assert abs((g["expected_equity_impact_if_taken"] or 0) - (0.02 * (1.0 - 1.0) / 2)) < 1e-9


def test_missing_sizing_skipped():
    rows = [
        {
            "reason_code": "CANDIDATE_LOW_PLANNED_R",
            "forward_outcome": "missed_tp_first",
            "realized_r_multiple": 1.0,
            "realized_r_conservative": 1.0,
        },
    ]
    s = build_mr_capital_impact_summary(rows, min_sample=1)
    assert s["global"]["strict"]["sample_size_with_sizing"] == 0
    assert s["global"]["strict"]["missing_sizing_fraction_rows"] == 1
