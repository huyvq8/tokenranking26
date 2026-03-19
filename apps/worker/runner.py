
from core.market_data.fetch import fetch_prices
from core.strategies.engine import run_strategies
from core.execution.simulator import execute_signals
from core.journal.logger import log_trades

def run_cycle():
    prices = fetch_prices()
    signals = run_strategies(prices)
    trades = execute_signals(signals)
    log_trades(trades)

if __name__ == "__main__":
    run_cycle()
