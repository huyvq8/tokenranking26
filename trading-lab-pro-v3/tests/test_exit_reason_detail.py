"""Close note → exit_reason_detail mapping."""
from __future__ import annotations

from core.profit.exit_policy import exit_reason_detail_from_note


def test_tp_hit() -> None:
    assert exit_reason_detail_from_note("TP kích hoạt (giá chạm take profit)", "tp_hit") == "tp"


def test_sl_hit() -> None:
    assert exit_reason_detail_from_note("SL kích hoạt (giá chạm stop loss)", "sl_hit") == "sl"


def test_timeout() -> None:
    assert exit_reason_detail_from_note("Đóng chủ động: đã giữ 5.0h (tối đa 4h)", "proactive_close") == "timeout"
