from core.universe.strategy_fit import score_symbol_all


def test_mr_score_negative_extension():
    row = {"priceChangePercent": "-6", "quoteVolume": "50000000"}
    feat = {"pos_in_range_24h": 0.2, "atr_pct": 0.02}
    th = {k: 0.1 for k in ["mean_reversion", "trend_following", "breakout_momentum", "liquidity_sweep_reversal"]}
    out = score_symbol_all(row, feat, th, single_strategy="mean_reversion")
    assert out["scores"]["mean_reversion"] >= 0.45
    assert any("MR_" in r for r in out["reasons"]["mean_reversion"])
