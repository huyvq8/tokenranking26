"""
Compute final opportunity score, TokenProfile integration, penalties (spec §9.4).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from engine.binance_universe_loader import SymbolInfo
from engine.behavior_profiler import profile_behavior
from engine.regime_profiler import derive_regime, profile_regime_detail
from engine.trendability_scorer import score_trendability
from engine.tradeability_scorer import score_tradeability
from engine.setup_readiness_scorer import score_setup_readiness
from engine.intelligence_local import (
    TokenProfile,
    build_token_features,
    classify_token,
    route_for_profile,
    DEFAULT_STRATEGY_NAMES,
)


@dataclass
class OpportunityRow:
    symbol: str
    base_asset: str
    market_type: str
    trendability_score: float
    tradeability_score: float
    setup_readiness_score: float
    final_score: float
    recommended_strategy: str
    regime: str
    price: float
    change_24h: float
    volume_24h: float
    regime_detail: str = ""
    token_type: str = ""
    shortability: str = ""
    hedge_policy: str = ""
    manipulation_risk: str = ""
    allowed_strategies: list = field(default_factory=list)
    blocked_strategies: list = field(default_factory=list)
    manipulation_penalty: float = 0.0
    event_penalty: float = 0.0
    behavior_metrics: dict = field(default_factory=dict)
    features_debug: dict = field(default_factory=dict)
    has_sufficient_ohlcv: bool = True
    rejection_reason: str | None = None
    funding_rate: float | None = None
    risk_profile: dict = field(default_factory=dict)

    def to_api_dict(self) -> dict:
        d = asdict(self)
        d["profile_json"] = json.dumps(
            {
                "token_type": self.token_type,
                "shortability": self.shortability,
                "hedge_policy": self.hedge_policy,
                "manipulation_risk": self.manipulation_risk,
                "allowed_strategies": self.allowed_strategies,
                "blocked_strategies": self.blocked_strategies,
                "risk_profile": self.risk_profile,
            },
            ensure_ascii=False,
        )
        d["behavior_json"] = json.dumps(self.behavior_metrics, ensure_ascii=False)
        return d


def _recommended_strategy(regime: str, change_24h: float) -> str:
    if regime == "high_momentum" and change_24h > 5:
        return "breakout"
    if regime == "high_momentum" and change_24h > 0:
        return "trend_long"
    if regime == "risk_off":
        return "short"
    if regime == "balanced" and change_24h < -3:
        return "pullback"
    if regime == "balanced":
        return "range"
    return "trend_long"


def _manipulation_penalty_map(risk: str) -> float:
    return {"low": 0.02, "medium": 0.08, "high": 0.18}.get(risk, 0.05)


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def score_opportunity(
    s: SymbolInfo,
    candles: list | None,
    *,
    weights: dict[str, float] | None = None,
    event_penalty: float = 0.0,
    funding_rate: float | None = None,
    classification_cfg: dict | None = None,
) -> OpportunityRow:
    """
    Full scoring with OHLCV + behavior + TokenProfile + route.
    candles: list of dicts from DB (open, high, low, close, volume) or empty.
    """
    w = weights or {"trendability": 0.35, "tradeability": 0.30, "setup_readiness": 0.35}
    quote = {"price": s.last_price, "volume_24h": s.quote_volume_24h}
    klines = candles or []
    features = build_token_features(s.base_asset, quote, klines, config=classification_cfg)
    profile = classify_token(s.base_asset, features)
    route = route_for_profile(profile, DEFAULT_STRATEGY_NAMES)

    behavior = profile_behavior(klines, lookback=min(50, len(klines) or 0)) if klines else {}

    atr_pct = features.get("atr_pct")
    regime_detail = profile_regime_detail(
        klines if klines else None,
        s.price_change_percent_24h,
        s.quote_volume_24h,
        float(atr_pct) if atr_pct is not None else None,
    )
    regime = derive_regime(s.price_change_percent_24h, s.quote_volume_24h)

    tr = score_trendability(s)
    tb = score_tradeability(s)
    sr = score_setup_readiness(s)

    if klines and len(klines) >= 10:
        dp = behavior.get("directional_persistence")
        if dp is not None:
            tr = _clamp01(tr + 0.18 * float(dp))
        fb = behavior.get("false_breakout_proxy")
        if fb is not None:
            tr = _clamp01(tr - 0.12 * min(float(fb), 1.0))
        wick_inst = behavior.get("wick_body_instability")
        if wick_inst is not None and wick_inst > 2.0:
            tr = _clamp01(tr - 0.06)
        wr = features.get("wick_ratio")
        if wr is not None and float(wr) > 2.5:
            tb = _clamp01(tb - 0.12)
        if regime_detail == "squeeze":
            sr = _clamp01(sr + 0.1)
        if regime_detail in ("panic", "high_volatility"):
            sr = _clamp01(sr - 0.08)

    manip_pen = _manipulation_penalty_map(profile.manipulation_risk)
    ev_pen = float(event_penalty or 0.0)
    combined = (
        w["trendability"] * tr
        + w["tradeability"] * tb
        + w["setup_readiness"] * sr
        - manip_pen
        - ev_pen
    )
    final = _clamp01(combined)

    rec = _recommended_strategy(regime, s.price_change_percent_24h)
    if rec == "short" and profile.shortability == "disabled":
        rec = "trend_long"  # avoid recommending short when policy blocks

    return OpportunityRow(
        symbol=s.symbol,
        base_asset=s.base_asset,
        market_type=s.market_type,
        trendability_score=round(tr, 4),
        tradeability_score=round(tb, 4),
        setup_readiness_score=round(sr, 4),
        final_score=round(final, 4),
        recommended_strategy=rec,
        regime=regime,
        price=s.last_price,
        change_24h=s.price_change_percent_24h,
        volume_24h=s.quote_volume_24h,
        regime_detail=regime_detail,
        token_type=profile.token_type,
        shortability=profile.shortability,
        hedge_policy=profile.hedge_policy,
        manipulation_risk=profile.manipulation_risk,
        allowed_strategies=list(route.allowed_strategies),
        blocked_strategies=list(route.blocked_strategies),
        manipulation_penalty=round(manip_pen, 4),
        event_penalty=round(ev_pen, 4),
        behavior_metrics=behavior,
        features_debug=features.get("debug_metrics") or {},
        has_sufficient_ohlcv=bool(klines and len(klines) >= 10),
        funding_rate=funding_rate,
        risk_profile=dict(profile.risk_profile or {}),
    )


# Backward-compatible alias
def score_symbol(s: SymbolInfo, weights: dict[str, float] | None = None) -> OpportunityRow:
    return score_opportunity(s, None, weights=weights)
