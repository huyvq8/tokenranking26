from core.observability.mr_forward_replay import classify_forward_path_long, classify_forward_path_long_detail


def _bar(t0: int, o: float, h: float, low: float, c: float):
    return [t0, o, h, low, c, 1.0]


def test_forward_missed_tp_first():
    entry = 100.0
    sl = 95.0
    tp = 105.0
    t0 = 1_700_000_000_000
    klines = [
        _bar(t0, 100, 101, 99, 100.5),
        _bar(t0 + 3_600_000, 100, 106, 99.5, 105),
    ]
    r = classify_forward_path_long(klines, reject_ts_ms=t0 - 1, entry=entry, stop=sl, take_profit=tp)
    assert r == "missed_tp_first"


def test_forward_stopped_first():
    entry = 100.0
    sl = 98.0
    tp = 105.0
    t0 = 1_700_000_000_000
    klines = [
        _bar(t0, 100, 100.5, 97, 97.5),
    ]
    r = classify_forward_path_long(klines, reject_ts_ms=t0 - 1, entry=entry, stop=sl, take_profit=tp)
    assert r == "stopped_first"


def test_forward_detail_tp_realized_uses_planned_r():
    entry = 100.0
    sl = 95.0
    tp = 105.0
    t0 = 1_700_000_000_000
    klines = [
        _bar(t0, 100, 101, 99, 100),
        _bar(t0 + 3_600_000, 100, 106, 99.5, 105),
    ]
    d = classify_forward_path_long_detail(
        klines,
        reject_ts_ms=t0 - 1,
        entry=entry,
        stop=sl,
        take_profit=tp,
        planned_r_multiple=0.75,
    )
    assert d["outcome"] == "missed_tp_first"
    assert d["outcome_type"] == "tp"
    assert d["realized_r_multiple"] == 0.75
    assert d["realized_r_conservative"] == 0.75
    assert abs(d["max_favorable_excursion_r"] - 1.2) < 1e-5


def test_forward_detail_sl_negative_one_r():
    entry = 100.0
    sl = 98.0
    tp = 105.0
    t0 = 1_700_000_000_000
    klines = [_bar(t0, 100, 100.5, 97, 97.5)]
    d = classify_forward_path_long_detail(klines, reject_ts_ms=t0 - 1, entry=entry, stop=sl, take_profit=tp)
    assert d["outcome"] == "stopped_first"
    assert d["realized_r_multiple"] == -1.0
    assert d["max_adverse_excursion_r"] >= 1.0
