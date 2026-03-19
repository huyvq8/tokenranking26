
import random

def fetch_prices():
    # placeholder for exchange / CMC API
    return {
        "BTC": 60000 + random.random()*1000,
        "ETH": 3000 + random.random()*50
    }
