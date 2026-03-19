# Trading Lab Pro v6
## Smart Short + Conditional Hedge Spec (Cursor-ready)

---

# 1. Overview

This document defines the upgrade of Trading Lab Pro v6 to support:

- Smart Short Engine (confirmation-based)
- Conditional Hedge Engine (profit-protection & multi-timeframe only)

Key principle:

> Do NOT short blindly after pump
> Do NOT hedge to rescue losing positions

---

# 2. Architecture

```
core/
  strategies/
    long/
    short/
      short_signal_engine.py
      short_patterns.py
      short_scoring.py
      short_entry_planner.py
      short_filters.py
      short_exit_manager.py
  hedge/
    hedge_decision_engine.py
    hedge_sizer.py
    hedge_executor.py
    hedge_unwind_engine.py
    hedge_rules.py
  risk/
  execution/
  review/
config/
  short_strategy.v1.json
  hedge_strategy.v1.json
```

---

# 3. Smart Short Engine

## 3.1 Supported Setups

### 1. Pump Exhaustion
- sudden price spike
- volume spike
- resistance touch
- failed continuation
- break micro structure down

### 2. Bull Trap
- breakout above resistance
- close back below
- confirmation bearish candle

### 3. Trend Pullback
- HTF downtrend
- pullback to EMA/supply
- lower high
- break down

---

## 3.2 Signal Interface

```python
class ShortSignal:
    side: str = "SHORT"
    setup_type: str
    entry_price: float
    stop_loss: float
    take_profit_levels: list
    confidence_score: float
    reasons: list
    invalidation_reason: str
    debug_metrics: dict
```

---

## 3.3 Scoring Rules (example)

- pump > ATR threshold: +2
- resistance touch: +2
- volume spike: +1
- RSI > 70: +1
- failed continuation: +2
- break structure: +3
- HTF downtrend: +2

Minimum score: 7

---

## 3.4 Filters

Reject short if:

- strong HTF uptrend
- no structure break
- clean breakout momentum
- high-impact news
- entry too far from invalidation

---

## 3.5 Entry Logic

- aggressive: early reversal candle
- confirmed: break + retest failure

---

## 3.6 Risk Rules

- SL above swing high + buffer
- RR >= 1.5
- partial TP at RR 1
- move SL to BE after TP1
- trailing after TP2

---

# 4. Conditional Hedge Engine

## 4.1 Hedge Types

- Protective hedge (lock profit)
- Multi-timeframe hedge
- Temporary hedge (short-term only)

---

## 4.2 Activation Conditions

### A. In Profit

- position PnL > threshold
- TP1 reached OR RR >= 1

### B. Multi-timeframe

- HTF bullish, LTF bearish pullback
- HTF bearish, LTF bullish pullback

---

## 4.3 Rejection Rules

Do NOT hedge if:

- position is losing
- no clear MTF alignment
- hedge used as stop-loss replacement

---

## 4.4 Hedge Sizing

- 20% – 50% of main position
- never equal size (1:1)

---

## 4.5 Hedge Lifecycle

Each hedge must include:

- reason
- entry
- invalidation
- target
- max duration

---

## 4.6 Unwind Logic

Close hedge when:

- pullback completes
- structure reclaims
- EMA reclaim
- timeout reached

---

# 5. Decision Layer

When position exists:

Priority:

1. HOLD
2. REDUCE
3. CLOSE
4. HEDGE (only if valid)

---

# 6. Config Schemas

## short_strategy.v1.json

- enable
- score_threshold
- setup toggles
- SL/TP rules
- filters

## hedge_strategy.v1.json

- enable
- only_if_in_profit
- min_profit_to_hedge
- allow_mtf
- max_hedge_ratio
- max_duration

---

# 7. Logging

## Short
- SHORT_SIGNAL_FOUND
- SHORT_REJECTED
- SHORT_ORDER_PLACED

## Hedge
- HEDGE_PLACED
- HEDGE_REJECTED
- HEDGE_UNWIND

---

# 8. Journal Tracking

Track:

## Short
- setup_type
- score
- RR
- outcome

## Hedge
- reason
- ratio
- pnl impact
- duration

---

# 9. Test Cases

## Short
- valid exhaustion short
- reject no confirmation

## Hedge
- allow when profit
- reject when loss
- correct unwind

---

# 10. Acceptance Criteria

System is valid when:

- no blind short after pump
- no hedge for losing trades
- hedge improves or protects PnL
- logs + journal available

---

# 11. Core Rule Summary

Short:
- must have confirmation

Hedge:
- only if profit OR MTF alignment
- must be partial + controlled

---

# END

