from core.universe.diversity import diversify_ordered_bases


def test_sector_cap_skips_overflow():
    ordered = ["BTC", "ETH", "SOL", "ZEC", "XMR"]
    sectors = {"BTC": "maj", "ETH": "maj", "SOL": "maj", "ZEC": "privacy", "XMR": "privacy"}
    out = diversify_ordered_bases(ordered, sectors, max_per_sector=2)
    assert out.count("maj") <= 2
    assert out.count("privacy") <= 2
    assert "BTC" in out
