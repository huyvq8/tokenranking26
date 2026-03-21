from core.market_data.client import Kline1h
from core.universe.feature_builder import build_features_from_klines


def _bar(o, h, l, c, v=1.0, t=0):
    return Kline1h(open=o, high=h, low=l, close=c, volume=v, open_time_ms=t)


def test_feature_builder_pos_in_range():
    ks = [_bar(100, 102, 99, 100 + i * 0.1, t=i) for i in range(30)]
    f = build_features_from_klines(ks)
    assert "pos_in_range_24h" in f
    assert 0.0 <= f["pos_in_range_24h"] <= 1.0
