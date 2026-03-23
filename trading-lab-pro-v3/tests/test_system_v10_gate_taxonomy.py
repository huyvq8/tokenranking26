from __future__ import annotations

import pytest

from core.system_v10.gate_taxonomy import (
    GATE_GROUPS,
    v10_attribution_for_reason_code,
)


@pytest.mark.parametrize(
    "code,group,stage",
    [
        ("BOT_EDGE_MIN_SCORE", "execution_safety", "BOT_EDGE"),
        ("VOLATILITY_REDUCED_TOO_SMALL", "execution_safety", "POST_SIZING"),
        ("PRE_SIZING_BELOW_MIN_EXECUTABLE", "execution_safety", "TRADABILITY_FLOOR"),
        ("PRE_BRAIN_TRADABILITY_GUARD", "execution_safety", "TRADABILITY_FLOOR"),
        ("BELOW_EXCHANGE_MIN_NOTIONAL", "execution_safety", "SIZING_EXCHANGE"),
        ("CONTEXT_GATE_FOO", "setup_validity", "CONTEXT_GATE"),
        ("MR_NO_REVERSAL_CONFIRMATION", "setup_validity", "SIGNAL_OR_STRUCTURE"),
        ("MAX_CONCURRENT_TRADES", "portfolio_intelligence", "CAPACITY"),
        ("SCALE_IN_REJECTED", "portfolio_intelligence", "SCALE_IN"),
        ("DAILY_KILL_SWITCH", "portfolio_intelligence", "RISK_STATE"),
        ("NOTIONAL_CAPPED_BY_POLICY", "portfolio_intelligence", "POLICY_CAP"),
    ],
)
def test_attribution_known_codes(code: str, group: str, stage: str) -> None:
    a = v10_attribution_for_reason_code(code)
    assert a["v10_gate_group"] == group
    assert a["v10_blocking_stage"] == stage
    assert a["v10_gate_group"] in GATE_GROUPS


def test_attribution_empty_reason() -> None:
    a = v10_attribution_for_reason_code("")
    assert a["v10_blocking_stage"] == "UNKNOWN"
