
def detect_regime(volatility, trend):

    if volatility > 2 and trend > 0:
        return "high_vol_trend"

    if volatility < 1:
        return "range"

    return "mixed"
