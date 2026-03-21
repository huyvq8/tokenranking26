from types import SimpleNamespace

from core.market_data.binance_http_telemetry import (
    binance_http_tick_begin,
    consume_binance_http_tick,
    record_binance_http_response,
)


def test_tick_records_429_and_weight():
    binance_http_tick_begin()
    r_ok = SimpleNamespace(status_code=200, headers={"X-MBX-USED-WEIGHT-1M": "42"})
    record_binance_http_response(r_ok)
    r_429 = SimpleNamespace(status_code=429, headers={"Retry-After": "17", "X-MBX-USED-WEIGHT-1M": "1200"})
    record_binance_http_response(r_429)
    out = consume_binance_http_tick()
    assert out["had_429"] is True
    assert out["count_429"] == 1
    assert out["last_retry_after"] == "17"
    assert out["weight_1m_max_seen"] == 1200


def test_consume_without_begin_returns_empty():
    consume_binance_http_tick()
    assert consume_binance_http_tick() == {}
