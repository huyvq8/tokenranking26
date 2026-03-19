# Trading Lab Pro v6
## Token Intelligence Layer Spec (Cursor-ready)

---

# 1. Purpose

Add a **Token Intelligence Layer** to classify each symbol based on trading behavior (not fundamentals) and route strategies accordingly.

Key goals:
- Avoid one-size-fits-all strategies
- Control short/hedge permissions per token type
- Adjust risk profile dynamically

Principles:
- Deterministic (rule-based) in v1
- Explainable (debug-friendly)
- Modular and pluggable into v6 pipeline

---

# 2. High-Level Architecture

```
core/
  intelligence/
    token_features.py
    token_classifier.py
    token_profile.py
    strategy_router.py
    strategy_policy_registry.py
config/
  token_classification.v1.json
  strategy_routing.v1.json
```

---

# 3. Pipeline Integration

New pipeline (insert before strategy execution):

```
1. load market data
2. build market context
3. build token features
4. classify token -> TokenProfile
5. route strategies (allowed/blocked)
6. run only allowed strategies (long/short)
7. apply token-aware risk rules
8. execute best candidate
9. review positions with token-aware rules
```

---

# 4. Token Types (Archetypes)

- major (BTC, ETH)
- large_cap_alt
- mid_cap_alt
- low_cap
- meme
- narrative (event-driven)

---

# 5. Token Features (Inputs)

Implement in `token_features.py`:

- liquidity:
  - avg_daily_volume
  - orderbook depth proxy (if available)
- volatility:
  - ATR (n)
  - realized volatility
- spread:
  - bid/ask spread proxy
- noise / wick ratio:
  - (upper_wick + lower_wick) / body
- breakout follow-through:
  - % of breakouts that continue vs fail
- mean reversion tendency:
  - reversion speed to VWAP/EMA
- pump-dump frequency:
  - large move count within window
- trend cleanliness:
  - trend persistence vs chop
- futures metrics (optional):
  - funding rate
  - OI change

All features must be logged in debug_metrics.

---

# 6. TokenProfile (Output)

Implement in `token_profile.py`:

```python
class TokenProfile:
    symbol: str
    token_type: str
    liquidity_tier: str          # high, medium, low
    volatility_tier: str         # low, medium, high, extreme
    manipulation_risk: str       # low, medium, high
    trend_cleanliness: str       # clean, mixed, noisy
    shortability: str            # allowed, restricted, disabled
    hedge_policy: str            # allowed, restricted, disabled
    preferred_strategies: list
    banned_strategies: list
    risk_profile: dict
    debug_metrics: dict
```

---

# 7. Classification Rules (v1 – deterministic)

Implement in `token_classifier.py` using thresholds from config.

Example logic:

- If liquidity high + low spread + clean trend → `major` or `large_cap_alt`
- If medium liquidity + higher volatility → `mid_cap_alt`
- If low liquidity + high pump frequency → `low_cap`
- If extreme volatility + high noise + sentiment spikes → `meme`
- If periodic spikes around events → `narrative`

Derive tiers:
- liquidity_tier: based on volume thresholds
- volatility_tier: ATR percentile
- manipulation_risk: function(liquidity, pump_freq, wick_ratio)

---

# 8. Strategy Policy Registry

Implement in `strategy_policy_registry.py`.

Define per-token-type policies:

### major
- enable: trend_follow, pullback_continuation
- short: restricted (need strong confirmation)
- hedge: allowed (profit/MTF only)

### large_cap_alt
- enable: breakout_retest, trend_continuation
- short: selective
- hedge: allowed (restricted)

### mid_cap_alt
- enable: momentum_long, exhaustion_short
- short: allowed
- hedge: restricted

### low_cap
- enable: scalp, trap_based
- disable: slow_swing
- short: highly restricted
- hedge: disabled

### meme
- enable: breakout_follow_only
- disable: early_short
- short: disabled (v1)
- hedge: disabled

### narrative
- enable: event_momentum
- short: allowed post-hype (high confidence)
- hedge: restricted

---

# 9. Strategy Router

Implement in `strategy_router.py`.

Responsibilities:
- Take `TokenProfile`
- Return:
  - allowed_strategies
  - blocked_strategies
  - short_policy overrides
  - hedge_policy overrides
  - risk adjustments

Example:

```python
route = router.route(profile)
# route.allowed_strategies -> ["trend_follow", "pullback"]
# route.blocked_strategies -> ["aggressive_short"]
```

---

# 10. Short Integration Rules

Short engine must read TokenProfile:

- major:
  - allow only confirmed reversal (BOS + failure)
- mid_cap:
  - allow exhaustion + trap shorts
- low_cap:
  - restrict (require very high score)
- meme:
  - disable in v1

---

# 11. Hedge Integration Rules

Hedge engine must read TokenProfile:

- allowed only if:
  - profile.hedge_policy == allowed/restricted
  - AND (position in profit OR clear MTF conflict)

Defaults:
- major: allowed
- large_cap_alt: restricted
- mid_cap_alt: restricted
- low_cap: disabled
- meme: disabled

---

# 12. Risk Profile Mapping

Attach risk per token type:

- major:
  - lower leverage, tighter spreads, longer holds
- mid_cap:
  - moderate leverage, faster TP
- low_cap:
  - very small size, fast exit, wider SL
- meme:
  - smallest size, no hedge, fast TP/SL

Example in `risk_profile`:

```json
{
  "max_leverage": 3,
  "risk_per_trade_pct": 0.5,
  "min_rr": 1.5,
  "tp_style": "scaled",
  "timeout_bars": 20
}
```

---

# 13. Config Files

## token_classification.v1.json
- volume thresholds
- ATR thresholds
- wick ratio thresholds
- pump frequency thresholds

## strategy_routing.v1.json
- mapping token_type -> allowed strategies
- short policy per type
- hedge policy per type

---

# 14. Logging

Add structured logs:

- TOKEN_FEATURES_BUILT
- TOKEN_CLASSIFIED
- TOKEN_PROFILE_BUILT
- STRATEGY_ROUTED
- STRATEGY_BLOCKED_BY_PROFILE

Include debug_metrics in logs.

---

# 15. Journal Fields

Store per trade:

- token_type
- liquidity_tier
- volatility_tier
- manipulation_risk
- strategy_used
- was_strategy_allowed
- short_allowed_flag
- hedge_allowed_flag

---

# 16. Test Cases

- classify BTC as major
- classify high-noise token as meme
- classify low-liquidity token as low_cap
- route strategies correctly per type
- block hedge for low_cap
- block short for meme

---

# 17. Acceptance Criteria

System is valid when:

- strategies differ across token types
- no aggressive short on meme
- hedge not used on low-cap/meme
- logs clearly show classification and routing decisions
- outputs are deterministic and explainable

---

# END

