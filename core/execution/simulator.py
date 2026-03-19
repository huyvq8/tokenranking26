
def execute_signals(signals):

    trades = []

    for s in signals:
        trades.append({
            "symbol": s["symbol"],
            "action": s["action"],
            "size": 100
        })

    return trades
