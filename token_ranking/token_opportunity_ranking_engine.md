# Token Opportunity Ranking Engine (Cursor-ready)

---

# 1. Goal

Build a **Token Opportunity Ranking Engine** that scans only tokens tradable on **Binance**, classifies them by trading behavior, analyzes historical price/candle behavior, and ranks the best trade candidates based on trendability, tradeability, and setup readiness.

This system is designed to answer:

- Which Binance-listed tokens are worth analyzing right now?
- Which tokens are easier to trade than others?
- Which tokens have a higher probability of forming clean trends or clean setups?
- Which strategy should be preferred for each token?

---

# 2. Key Change from Previous Design

Previous design assumed a broad market universe from CMC.

New requirement:

> Restrict the entire universe to **Binance tradable symbols only**.

That means:
- CMC is optional as a metadata enrichment source
- **Binance exchange info becomes the primary universe source**
- Only symbols available on Binance spot/futures (depending on configuration) are allowed into the scanning pipeline

This makes the engine more practical for direct execution and avoids ranking tokens that cannot actually be traded on Binance.

---

# 3. Final System Name

Use this name in the project:

> **Token Opportunity Ranking Engine**

Alternative internal description:

> Binance-only universe scanning, token classification, historical behavior profiling, and opportunity ranking pipeline.

---

# 4. High-Level Architecture

```text
core/opportunity/
  binance_universe_loader.py
  universe_filter.py
  metadata_enricher.py
  behavior_profiler.py
  regime_profiler.py
  trendability_scorer.py
  tradeability_scorer.py
  setup_readiness_scorer.py
  opportunity_ranker.py
  watchlist_builder.py
  candidate_selector.py

core/intelligence/
  token_features.py
  token_classifier.py
  token_profile.py
  strategy_router.py

config/
  opportunity_engine.v1.json
  token_classification.v1.json
  strategy_routing.v1.json

docs/
  token-opportunity-ranking-engine.md
```

---

# 5. Universe Definition (Binance Only)

## 5.1 Primary universe source
Use Binance as the canonical tradable universe.

Possible sources:
- Binance Spot exchange info
- Binance Futures exchange info

## 5.2 Universe modes
Support configuration modes:

- `spot_only`
- `futures_only`
- `spot_and_futures`

## 5.3 Basic filtering rules
Only include symbols that satisfy:
- quote asset allowed (default: `USDT`)
- trading status is active
- symbol is not halted
- symbol is not delisted
- symbol is not leveraged token unless explicitly allowed
- symbol has enough historical OHLCV data

Default exclusions:
- stablecoins
- fiat pairs
- BULL/BEAR leveraged products
- very new listings with insufficient history

---

# 6. Role of CMC After Binance Restriction

CMC is no longer the primary universe provider.

Use CMC only as an optional enrichment layer for:
- tags / categories
- sector labels
- market cap metadata
- narrative hints

Important:
- If CMC quota is limited, the engine must still work without CMC
- The ranking engine must not depend on CMC availability to run
- Trading behavior classification must rely mainly on Binance OHLCV and market behavior data

---

# 7. Pipeline Overview

```text
1. Load Binance tradable universe
2. Filter symbols by market rules
3. Pull OHLCV/history for each allowed symbol
4. Build token features from price/candle behavior
5. Build TokenProfile using trading-oriented classification
6. Detect current regime and setup context
7. Calculate:
   - Trendability Score
   - Tradeability Score
   - Setup Readiness Score
8. Compute Final Opportunity Score
9. Rank candidates by strategy type
10. Build watchlists and top trade candidates
11. Pass top symbols to Strategy Router / execution layer
```

---

# 8. Detailed Process

## 8.1 Binance Universe Loading
Implement `binance_universe_loader.py`.

Responsibilities:
- fetch all tradable symbols from Binance
- support spot and/or futures
- normalize symbol metadata
- mark symbol status and eligibility

Output example:

```json
{
  "symbol": "SOLUSDT",
  "market_type": "futures",
  "status": "TRADING",
  "base_asset": "SOL",
  "quote_asset": "USDT",
  "is_eligible": true
}
```

---

## 8.2 Universe Filtering
Implement `universe_filter.py`.

Rules:
- include only `USDT` pairs by default
- exclude symbols with insufficient volume/history
- exclude leveraged tokens
- exclude stable/stable pairs
- exclude symbols below minimum liquidity threshold

Suggested config fields:
- `allowed_quote_assets`
- `exclude_stablecoins`
- `exclude_leveraged_tokens`
- `min_listing_days`
- `min_avg_daily_volume_usd`
- `min_ohlcv_bars`

Result:
> Tradable Binance universe

---

## 8.3 Historical Data Collection
Use Binance OHLCV as the main market data source.

Need support for:
- 5m
- 15m
- 1h
- 4h
- 1d

For each symbol, collect enough history to compute:
- ATR
- volatility percentiles
- breakout statistics
- trend persistence
- mean reversion tendency
- pump-dump frequency

Recommended approach:
- store OHLCV locally in database/cache
- update incrementally
- avoid repeated full-history fetches

---

## 8.4 Token Classification
Use the existing Token Intelligence approach, but apply it only to Binance-listed symbols.

Classification is trading-oriented, not purely fundamental.

Token types:
- major
- large_cap_alt
- mid_cap_alt
- low_cap
- meme
- narrative

Inputs:
- liquidity
- volatility
- wick/noise ratio
- breakout quality
- pump frequency
- trend cleanliness
- optional CMC tags if available

Output:
- TokenProfile
- allowed strategies
- short policy
- hedge policy
- risk profile

---

## 8.5 Historical Behavior Profiling
Implement `behavior_profiler.py`.

Purpose:
Build a historical trading behavior fingerprint for each Binance symbol.

Questions to answer:
- Does this token trend cleanly or trade noisily?
- Do breakouts usually continue or fail?
- Does it revert quickly after spikes?
- Is it more suitable for momentum, pullback, trap short, or mean reversion?

Features to compute:
- breakout follow-through rate
- false breakout rate
- directional persistence score
- wick/body instability score
- mean reversion speed
- post-pump continuation probability
- post-pump exhaustion probability

---

## 8.6 Regime Profiling
Implement `regime_profiler.py`.

Purpose:
Identify whether the token is currently in:
- uptrend
- downtrend
- range/chop
- squeeze
- expansion
- panic/high-volatility state

This is important because a token may be historically trendable but not currently in a favorable regime.

---

# 9. Scoring System

## 9.1 Trendability Score
Implement in `trendability_scorer.py`.

Measures the probability that a token can form and sustain a clean directional move.

Example factors:
- ADX strength
- EMA slope alignment
- structure persistence
- breakout continuation history
- low chop ratio
- directional range efficiency

Example pseudo-formula:

```text
Trendability Score =
  ADX score
+ EMA slope score
+ breakout continuation score
+ directional persistence score
- chop penalty
- wick/noise penalty
```

---

## 9.2 Tradeability Score
Implement in `tradeability_scorer.py`.

Measures how easy the token is to actually trade in execution terms.

Example factors:
- liquidity quality
- spread quality
- volatility suitability
- slippage risk
- manipulation risk
- consistency of candle behavior

Example pseudo-formula:

```text
Tradeability Score =
  liquidity score
+ spread score
+ volatility quality score
- slippage penalty
- manipulation penalty
- noise penalty
```

---

## 9.3 Setup Readiness Score
Implement in `setup_readiness_scorer.py`.

Measures whether the token is near a potentially actionable setup right now.

Example factors:
- near breakout level
- pullback to key EMA/VWAP
- volatility compression
- volume expansion
- structure clarity
- regime alignment

Example pseudo-formula:

```text
Setup Readiness Score =
  breakout proximity
+ compression score
+ volume expansion score
+ structure quality score
+ regime alignment score
```

---

## 9.4 Final Opportunity Score
Combine the previous scores into one ranking metric.

Example:

```text
Final Opportunity Score =
  Trendability Score
+ Tradeability Score
+ Setup Readiness Score
- Manipulation Risk Penalty
- Event Risk Penalty
```

This score should be configurable and explainable.

---

# 10. Ranking Outputs

Do not produce only one global list.

Produce multiple ranked lists:
- Top trend-long candidates
- Top breakout candidates
- Top pullback candidates
- Top short candidates
- Top low-risk candidates
- Top high-liquidity candidates

This is important because different strategies need different candidate profiles.

Implement in `opportunity_ranker.py` and `watchlist_builder.py`.

---

# 11. Strategy Routing Integration

After ranking, send selected symbols into strategy routing.

Example flow:

```text
Universe -> Features -> TokenProfile -> Opportunity Scores -> Ranking -> Strategy Router -> Signal Engine
```

The Strategy Router should decide:
- which strategy families are allowed
- whether short is allowed/restricted
- whether hedge is allowed/restricted
- what risk profile to use

Examples:
- majors: trend/pullback preferred
- mid-caps: momentum + exhaustion short
- low-caps: trap/scalp only
- meme: breakout follow only, no early short

---

# 12. Binance-Only Design Implications

Because the system is Binance-only, update assumptions as follows:

## 12.1 Symbol format
Use Binance-native symbols such as:
- BTCUSDT
- ETHUSDT
- SIRENUSDT

## 12.2 Execution alignment
Only rank assets that can actually be executed by your Binance adapter.

## 12.3 Data consistency
Use Binance candles as the source of truth for all price-history calculations.

## 12.4 Optional futures intelligence
If futures mode is enabled, optionally enrich with:
- funding rate
- open interest
- long/short crowding proxies

---

# 13. Data Storage Design

Recommended tables:

## `symbols`
- symbol
- market_type
- base_asset
- quote_asset
- status
- listing_date
- is_eligible

## `ohlcv`
- symbol
- timeframe
- ts
- open
- high
- low
- close
- volume

## `token_profiles`
- symbol
- token_type
- liquidity_tier
- volatility_tier
- manipulation_risk
- trend_cleanliness
- shortability
- hedge_policy
- risk_profile_json
- debug_metrics_json

## `opportunity_scores`
- symbol
- scan_time
- trendability_score
- tradeability_score
- setup_readiness_score
- final_score
- recommended_strategy
- regime

## `ranked_watchlists`
- scan_time
- list_type
- rank
- symbol
- score

---

# 14. Configuration

Create `config/opportunity_engine.v1.json`.

Suggested fields:

```json
{
  "universe_mode": "futures_only",
  "allowed_quote_assets": ["USDT"],
  "exclude_stablecoins": true,
  "exclude_leveraged_tokens": true,
  "min_listing_days": 30,
  "min_avg_daily_volume_usd": 1000000,
  "min_ohlcv_bars": 500,
  "timeframes": ["5m", "15m", "1h", "4h", "1d"],
  "top_n_per_watchlist": 20,
  "scoring_weights": {
    "trendability": 0.35,
    "tradeability": 0.30,
    "setup_readiness": 0.35
  }
}
```

---

# 15. Logging

Add structured logs:
- BINANCE_UNIVERSE_LOADED
- UNIVERSE_FILTERED
- OHLCV_PROFILE_BUILT
- TOKEN_PROFILE_BUILT
- REGIME_PROFILE_BUILT
- OPPORTUNITY_SCORED
- WATCHLIST_BUILT
- CANDIDATE_SELECTED

Each log should include:
- symbol
- market_type
- score breakdown
- token_type
- regime
- rejection reasons if excluded

---

# 16. Journal / Analytics

Track whether the ranking engine is actually useful.

Store:
- symbol rank at entry time
- score breakdown at entry time
- token_type
- regime
- strategy used
- outcome after 1h / 4h / 24h
- whether high-ranked tokens outperform lower-ranked tokens

Goal:
Validate that ranking meaningfully improves candidate selection.

---

# 17. Test Cases

Must include:

- load only Binance tradable symbols
- exclude non-USDT pairs by default
- exclude leveraged tokens
- reject symbols with insufficient history
- compute Trendability Score correctly
- compute Tradeability Score correctly
- compute Setup Readiness Score correctly
- rank watchlists correctly
- route strategy based on TokenProfile
- block hedge for low-cap/meme tokens
- block aggressive short for meme tokens

---

# 18. Acceptance Criteria

The engine is valid when:

- It only scans Binance-tradable symbols
- It filters universe correctly before scoring
- It ranks symbols using explainable score components
- It produces useful top candidate watchlists by strategy type
- It integrates with TokenProfile and Strategy Router
- It can operate without CMC if needed
- It improves trade candidate selection quality over naive symbol scanning

---

# 19. Prompt for Cursor

```md
Implement a Token Opportunity Ranking Engine for Trading Lab Pro.

New requirement:
The engine must scan only Binance tradable symbols, not the full CMC market universe.

Goals:
- Build a Binance-only token universe
- Filter symbols by tradability and minimum market quality
- Use Binance OHLCV/history as the main source of behavior analysis
- Optionally use CMC only for metadata enrichment (tags, sector, market cap)
- Classify tokens by trading behavior
- Compute Trendability Score, Tradeability Score, and Setup Readiness Score
- Rank the best Binance symbols for trading opportunities
- Build watchlists by strategy type
- Integrate results into TokenProfile and Strategy Router

Add modules:
- core/opportunity/binance_universe_loader.py
- core/opportunity/universe_filter.py
- core/opportunity/metadata_enricher.py
- core/opportunity/behavior_profiler.py
- core/opportunity/regime_profiler.py
- core/opportunity/trendability_scorer.py
- core/opportunity/tradeability_scorer.py
- core/opportunity/setup_readiness_scorer.py
- core/opportunity/opportunity_ranker.py
- core/opportunity/watchlist_builder.py
- core/opportunity/candidate_selector.py

Add config:
- config/opportunity_engine.v1.json

Rules:
- default universe mode: futures_only
- default quote asset: USDT
- exclude leveraged tokens
- exclude stablecoins
- require enough history and minimum average volume
- rank only Binance tradable symbols
- keep scoring deterministic and explainable
- provide rich debug metrics and structured logs
```

---

# 20. Summary

This engine is a **Binance-only universe scanning and ranking system**.

It does not try to score the entire crypto market.
Instead, it scores only symbols that can actually be traded on Binance, making the output directly actionable for your trading system.

Core idea:

> Binance universe -> behavior profiling -> token classification -> opportunity scoring -> ranked watchlists -> strategy execution

---

# END

