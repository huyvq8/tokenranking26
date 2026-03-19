
# Trading Lab Pro v3

Advanced paper‑trading research environment designed for strategy experimentation,
continuous learning, and AI‑assisted reflection.

## New in v3

- Backtest engine
- Telegram reporting
- Auto watchlist builder
- Market regime detection
- Recommendation engine improvements
- Daily AI reflection loop

## Core Modules

core/
 ├ market_data        -> price + volume ingestion
 ├ strategies         -> multi strategy signals
 ├ risk               -> position sizing / limits
 ├ execution          -> paper order simulator
 ├ portfolio          -> balance + PnL
 ├ journal            -> trade journal
 ├ reflection         -> AI reflection engine
 ├ recommendation     -> next‑day suggestions
 ├ backtest           -> historical strategy testing
 └ regime             -> volatility/trend classification

## Automation Loop

1. Fetch market data
2. Detect market regime
3. Generate strategy signals
4. Risk filter
5. Simulate execution
6. Update portfolio
7. Log trade journal
8. End‑of‑day reflection
9. Strategy recommendations

## Run

Install deps:

pip install -r requirements.txt

Start API

python apps/api/server.py

Start worker

python apps/worker/runner.py

Dashboard (basic)

python apps/dashboard/app.py
