"""
Token Intelligence (local copy): features -> TokenProfile -> strategy route.
Config: token_ranking/config/token_classification.v1.json + strategy_routing.v1.json
Aligned with trading-lab-pro-v3/core/intelligence.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
_CLASS_PATH = _CONFIG_DIR / "token_classification.v1.json"
_ROUTING_PATH = _CONFIG_DIR / "strategy_routing.v1.json"

_DEFAULT_ROUTING = {
    "major": {"allowed_strategies": [], "banned_strategies": [], "shortability": "restricted", "hedge_policy": "allowed", "risk_profile": {}},
    "large_cap_alt": {"allowed_strategies": [], "banned_strategies": [], "shortability": "allowed", "hedge_policy": "restricted", "risk_profile": {}},
    "mid_cap_alt": {"allowed_strategies": [], "banned_strategies": [], "shortability": "allowed", "hedge_policy": "restricted", "risk_profile": {}},
    "low_cap": {"allowed_strategies": [], "banned_strategies": [], "shortability": "restricted", "hedge_policy": "disabled", "risk_profile": {}},
    "meme": {"allowed_strategies": [], "banned_strategies": [], "shortability": "disabled", "hedge_policy": "disabled", "risk_profile": {}},
    "narrative": {"allowed_strategies": [], "banned_strategies": [], "shortability": "allowed", "hedge_policy": "restricted", "risk_profile": {}},
}


@dataclass
class TokenProfile:
    symbol: str
    token_type: str
    liquidity_tier: str
    volatility_tier: str
    manipulation_risk: str
    trend_cleanliness: str
    shortability: str
    hedge_policy: str
    short_min_score_override: int | None
    preferred_strategies: list
    banned_strategies: list
    risk_profile: dict
    debug_metrics: dict

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RouteResult:
    allowed_strategies: list
    blocked_strategies: list
    short_policy: str
    hedge_policy: str
    short_min_score_override: int | None
    risk_profile: dict


def load_classification_config() -> dict:
    if _CLASS_PATH.exists():
        try:
            return json.loads(_CLASS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"enabled": True, "major_symbols": ["BTC", "ETH"], "feature_lookback": 20, "pump_pct_threshold": 5.0}


def load_routing_config() -> dict:
    if _ROUTING_PATH.exists():
        try:
            return json.loads(_ROUTING_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return _DEFAULT_ROUTING.copy()


def _ohlcv(c: Any) -> tuple[float, float, float, float, float]:
    if isinstance(c, dict):
        o, h, lo, cl, v = c.get("open"), c.get("high"), c.get("low"), c.get("close"), c.get("volume")
    else:
        o = getattr(c, "open", 0)
        h = getattr(c, "high", 0)
        lo = getattr(c, "low", 0)
        cl = getattr(c, "close", 0)
        v = getattr(c, "volume", 0)
    return (float(o or 0), float(h or 0), float(lo or 0), float(cl or 0), float(v or 0))


def _atr(candles: list, period: int = 14) -> float | None:
    if not candles or len(candles) < 2 or period < 1:
        return None
    tr_list = []
    prev_close = None
    for c in candles:
        o, h, lo, cl, _ = _ohlcv(c)
        if prev_close is None:
            tr = h - lo
        else:
            tr = max(h - lo, abs(h - prev_close), abs(lo - prev_close))
        tr_list.append(tr)
        prev_close = cl
    if len(tr_list) < period:
        return sum(tr_list) / len(tr_list) if tr_list else None
    return sum(tr_list[-period:]) / period


def _wick_ratio(candles: list, lookback: int = 5) -> float | None:
    if not candles or lookback < 1:
        return None
    total_ratio = 0.0
    n = 0
    for c in candles[-lookback:]:
        o, h, lo, cl, _ = _ohlcv(c)
        body = abs(cl - o) or 1e-10
        upper = h - max(o, cl)
        lower = min(o, cl) - lo
        total_ratio += (upper + lower) / body
        n += 1
    return total_ratio / n if n else None


def _pump_frequency_proxy(candles: list, pct_threshold: float = 5.0, lookback: int = 20) -> int:
    if not candles or lookback < 1:
        return 0
    count = 0
    for c in candles[-lookback:]:
        o, _, _, cl, _ = _ohlcv(c)
        if o and abs(cl - o) / o * 100 >= pct_threshold:
            count += 1
    return count


def build_token_features(
    symbol: str,
    quote: dict[str, Any],
    klines: list,
    config: dict | None = None,
) -> dict:
    cfg = config or load_classification_config()
    lookback = int(cfg.get("feature_lookback", 20))
    price = float(quote.get("price") or 0)
    volume_24h = float(quote.get("volume_24h") or 0)
    avg_daily_volume = volume_24h
    atr = _atr(klines, 14)
    atr_pct = (atr / price * 100) if (atr and price) else None
    wick_ratio = _wick_ratio(klines, min(lookback, len(klines) or 1))
    pump_freq = _pump_frequency_proxy(
        klines,
        pct_threshold=float(cfg.get("pump_pct_threshold", 5.0)),
        lookback=lookback,
    )
    debug_metrics = {
        "symbol": symbol,
        "avg_daily_volume": avg_daily_volume,
        "atr": atr,
        "atr_pct": atr_pct,
        "wick_ratio": wick_ratio,
        "pump_frequency_proxy": pump_freq,
        "lookback": lookback,
    }
    return {
        "symbol": symbol,
        "avg_daily_volume": avg_daily_volume,
        "atr": atr,
        "atr_pct": atr_pct,
        "wick_ratio": wick_ratio,
        "pump_frequency_proxy": pump_freq,
        "debug_metrics": debug_metrics,
    }


def classify_token_type(features: dict, cfg: dict) -> tuple[str, str, str, str, str, dict]:
    if not cfg.get("enabled", True):
        return ("mid_cap_alt", "medium", "medium", "medium", "mixed", features.get("debug_metrics", {}))
    symbol = (features.get("symbol") or "").strip().upper()
    major_list = [s.strip().upper() for s in cfg.get("major_symbols", ["BTC", "ETH"])]
    if symbol in major_list:
        return ("major", "high", "low", "low", "clean", {**features.get("debug_metrics", {}), "reason": "major_symbols"})

    vol = float(features.get("avg_daily_volume", 0) or 0)
    atr_pct = features.get("atr_pct")
    wick = features.get("wick_ratio")
    pump_freq = int(features.get("pump_frequency_proxy", 0) or 0)

    vt = cfg.get("volume_tiers") or {}
    high_min = float(vt.get("high_min", 50_000_000))
    medium_min = float(vt.get("medium_min", 5_000_000))
    if vol >= high_min:
        liquidity_tier = "high"
    elif vol >= medium_min:
        liquidity_tier = "medium"
    else:
        liquidity_tier = "low"

    at = cfg.get("atr_pct_tiers") or {}
    low_max_atr = float(at.get("low_max", 2.0))
    medium_max_atr = float(at.get("medium_max", 4.0))
    high_max_atr = float(at.get("high_max", 8.0))
    if atr_pct is None:
        volatility_tier = "medium"
    elif atr_pct <= low_max_atr:
        volatility_tier = "low"
    elif atr_pct <= medium_max_atr:
        volatility_tier = "medium"
    elif atr_pct <= high_max_atr:
        volatility_tier = "high"
    else:
        volatility_tier = "extreme"

    wick_noisy_min = float(cfg.get("wick_ratio_noisy_min", 2.0))
    trend_cleanliness = "noisy" if (wick is not None and wick >= wick_noisy_min) else ("clean" if liquidity_tier == "high" else "mixed")

    pump_low = int(cfg.get("pump_frequency_low_cap_min", 4))
    pump_meme = int(cfg.get("pump_frequency_meme_min", 6))
    if volatility_tier == "extreme" and (wick or 0) >= wick_noisy_min and pump_freq >= pump_meme:
        token_type = "meme"
        manipulation_risk = "high"
    elif liquidity_tier == "low" and pump_freq >= pump_low:
        token_type = "low_cap"
        manipulation_risk = "high"
    elif liquidity_tier == "low":
        token_type = "low_cap"
        manipulation_risk = "medium"
    elif liquidity_tier == "high" and volatility_tier in ("low", "medium"):
        token_type = "large_cap_alt"
        manipulation_risk = "low"
    elif liquidity_tier == "medium":
        token_type = "mid_cap_alt"
        manipulation_risk = "medium"
    else:
        token_type = "mid_cap_alt"
        manipulation_risk = "medium"

    debug = {**features.get("debug_metrics", {}), "liquidity_tier": liquidity_tier, "volatility_tier": volatility_tier}
    return (token_type, liquidity_tier, volatility_tier, manipulation_risk, trend_cleanliness, debug)


def get_policy_for_token_type(token_type: str, routing_config: dict | None = None) -> dict:
    cfg = routing_config if routing_config is not None else load_routing_config()
    policy = cfg.get(token_type) or _DEFAULT_ROUTING.get(token_type) or _DEFAULT_ROUTING["mid_cap_alt"]
    return {
        "allowed_strategies": list(policy.get("allowed_strategies", [])),
        "banned_strategies": list(policy.get("banned_strategies", [])),
        "shortability": policy.get("shortability", "allowed"),
        "hedge_policy": policy.get("hedge_policy", "restricted"),
        "short_min_score_override": policy.get("short_min_score_override"),
        "risk_profile": dict(policy.get("risk_profile", {})),
    }


def classify_token(symbol: str, features: dict) -> TokenProfile:
    ccfg = load_classification_config()
    rcfg = load_routing_config()
    token_type, liq, vol, manip, trend, debug = classify_token_type(features, ccfg)
    policy = get_policy_for_token_type(token_type, rcfg)
    return TokenProfile(
        symbol=symbol,
        token_type=token_type,
        liquidity_tier=liq,
        volatility_tier=vol,
        manipulation_risk=manip,
        trend_cleanliness=trend,
        shortability=policy.get("shortability", "allowed"),
        hedge_policy=policy.get("hedge_policy", "restricted"),
        short_min_score_override=policy.get("short_min_score_override"),
        preferred_strategies=policy.get("allowed_strategies", []),
        banned_strategies=policy.get("banned_strategies", []),
        risk_profile=policy.get("risk_profile", {}),
        debug_metrics=debug,
    )


def route_for_profile(profile: TokenProfile, all_strategy_names: list[str] | None = None) -> RouteResult:
    allowed = list(profile.preferred_strategies) if profile.preferred_strategies else []
    banned = list(profile.banned_strategies) if profile.banned_strategies else []
    if all_strategy_names and not allowed:
        allowed = [s for s in all_strategy_names if s not in banned]
    elif not allowed and all_strategy_names:
        allowed = list(all_strategy_names)
    blocked = [s for s in (all_strategy_names or []) if s not in allowed] if all_strategy_names else banned
    return RouteResult(
        allowed_strategies=allowed,
        blocked_strategies=blocked,
        short_policy=profile.shortability,
        hedge_policy=profile.hedge_policy,
        short_min_score_override=getattr(profile, "short_min_score_override", None),
        risk_profile=dict(profile.risk_profile or {}),
    )


DEFAULT_STRATEGY_NAMES = [
    "trend_following",
    "breakout_momentum",
    "mean_reversion",
    "liquidity_sweep_reversal",
]
