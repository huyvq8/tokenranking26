from core.universe.hysteresis import stabilize_dynamic_ranked


def test_hysteresis_retains_weak_until_sticky_expires():
    cfg = {"entry_rank_threshold": 10, "exit_rank_threshold": 15, "sticky_hold_refreshes": 3}
    ranked = ["A", "B", "C", "D", "E"]
    prev = {
        "execution_symbols": ["OLD", "A"],
        "execution_details": [
            {"symbol": "OLD", "source": "dynamic", "pinned": False},
            {"symbol": "A", "source": "both", "pinned": False},
        ],
    }
    sticky = {"version": 1, "refresh_seq": 9, "symbols": {"OLD": {"first_seen_refresh": 9}}}
    out, st = stabilize_dynamic_ranked(ranked, prev, cfg, sticky)
    assert "OLD" in out
    assert st["refresh_seq"] == 10


def test_hysteresis_drops_after_sticky_when_rank_bad():
    cfg = {"entry_rank_threshold": 2, "exit_rank_threshold": 3, "sticky_hold_refreshes": 1}
    ranked = ["A", "B", "C"]
    prev = {
        "execution_symbols": ["Z"],
        "execution_details": [{"symbol": "Z", "source": "dynamic", "pinned": False}],
    }
    sticky = {"version": 1, "refresh_seq": 5, "symbols": {"Z": {"first_seen_refresh": 4}}}
    out, _ = stabilize_dynamic_ranked(ranked, prev, cfg, sticky)
    assert "Z" not in out
