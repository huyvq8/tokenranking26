# So sánh Token Intelligence Layer Spec với bản hiện tại và điểm cần học hỏi

## 1. So sánh trực tiếp (Spec vs Hiện tại)

| Hạng mục | Spec (token_intelligence_layer_spec.md) | Bản hiện tại | Khoảng trống |
|----------|----------------------------------------|--------------|--------------|
| **Token classification** | `core/intelligence/`: token_features, token_classifier, token_profile, strategy_router, policy_registry | Không có module `intelligence/`. Không phân loại token theo type. | **Toàn bộ layer chưa có** |
| **Token types (archetypes)** | major, large_cap_alt, mid_cap_alt, low_cap, meme, narrative | Mọi symbol dùng chung logic, không có khái niệm major/meme/low_cap. | Cần thêm archetype và config |
| **Token features** | liquidity (volume, depth), volatility (ATR, realized vol), spread, wick ratio, breakout follow-through, mean reversion, pump frequency, trend cleanliness, funding/OI | Có: quote (price, percent_change_24h, volume_24h), klines (OHLCV), ATR trong volatility_guard/sl_tp_update. **Không** có: wick ratio, breakout follow-through, pump frequency, trend cleanliness, funding. | Thiếu nhiều feature làm input cho classifier |
| **TokenProfile** | token_type, liquidity_tier, volatility_tier, manipulation_risk, trend_cleanliness, shortability, hedge_policy, preferred/banned strategies, risk_profile | Không có. Short/hedge điều khiển toàn cục (config), không theo từng token. | Cần struct profile + gắn vào pipeline |
| **Pipeline** | 1–9: market data → context → **token features → classify → route strategies** → run allowed only → token-aware risk → execute → review with token-aware | 1. quotes 2. regime 3. **strategies_to_use chung cho mọi symbol** 4. risk/sizing chung 5. execute 6. review. **Không có bước build features / classify / route theo token.** | Chèn bước features → classify → route trước strategy loop |
| **Strategy routing** | Per token_type: allowed/blocked strategies, short policy, hedge policy, risk adjustments | `build_strategy_set()` hoặc single_strategy; cùng bộ strategy cho mọi symbol. Short: short_strategy.v1.json (global). Hedge: hedge_strategy.v1.json (global). | Cần registry policy theo token_type + router trả allowed/blocked/overrides |
| **Short integration** | major: only confirmed reversal; mid_cap: exhaustion+trap; low_cap: very high score; meme: disable | Smart Short: min_score, 3 setup, filter (HTF). **Không** đọc profile; không tắt short theo token (vd. meme). | Short engine phải đọc TokenProfile (shortability, score threshold theo type) |
| **Hedge integration** | Chỉ hedge nếu profile.hedge_policy in (allowed/restricted) **và** (profit hoặc MTF). Default: major allowed, low_cap/meme disabled. | Hedge: hedge_strategy.v1.json (enabled, only_if_in_profit). **Không** có policy theo token. | Hedge decision cần kiểm tra profile.hedge_policy trước khi allowed |
| **Risk profile** | Per token_type: max_leverage, risk_per_trade_pct, min_rr, tp_style, timeout_bars | Risk: risk.active.json, default_risk_pct; sizing/volatility chung. **Không** điều chỉnh risk theo token. | Cần risk_profile theo token_type và áp vào sizing/SL/TP/timeout |
| **Config** | token_classification.v1.json (thresholds), strategy_routing.v1.json (type → strategies, short, hedge) | Có profit, risk, short_strategy, hedge_strategy. **Không** có token classification / routing. | Thêm 2 file config và load trong pipeline |
| **Logging** | TOKEN_FEATURES_BUILT, TOKEN_CLASSIFIED, TOKEN_PROFILE_BUILT, STRATEGY_ROUTED, STRATEGY_BLOCKED_BY_PROFILE + debug_metrics | Có SHORT_SIGNAL_FOUND, HEDGE_PLACED/REJECTED, proactive. **Không** log classification/routing. | Thêm log có cấu trúc cho intelligence layer |
| **Journal** | token_type, liquidity_tier, volatility_tier, manipulation_risk, strategy_used, was_strategy_allowed, short_allowed_flag, hedge_allowed_flag | Có: symbol, strategy_name, setup_type, hedge_reason, hedge_ratio. **Không** có: token_type, tiers, manipulation_risk, flags allowed. | Thêm cột journal cho phân tích và học theo token type |
| **Tests** | Classify BTC major, high-noise→meme, low-liq→low_cap; route đúng; block hedge low_cap, block short meme | Test short setups, v4 journal. **Không** test classification/routing. | Thêm test cho classifier và router |

---

## 2. Điểm cần học hỏi để hoàn thiện dự án (chuyên nghiệp, thông minh)

### 2.1 Nguyên tắc thiết kế

- **Không one-size-fits-all**: Spec nhấn mạnh “avoid one-size-fits-all”. Hiện tại mọi symbol dùng cùng strategy set và cùng risk/short/hedge rule → cần **routing theo token type** và **risk profile theo type**.
- **Deterministic + explainable (v1)**: Rule-based, có config threshold, debug_metrics đầy đủ → dễ audit và support, phù hợp production.
- **Modular, pluggable**: Intelligence layer tách riêng (features → classifier → profile → router) để có thể tắt/bật hoặc thay bằng model sau này.

### 2.2 Kiểm soát rủi ro theo loại token

- **Short**: Meme/low_cap dễ bị squeeze; spec: meme disable short, low_cap highly restricted. **Học hỏi**: Short engine phải đọc `TokenProfile.shortability` (allowed/restricted/disabled) và có thể tăng `min_score` cho low_cap.
- **Hedge**: Tránh hedge trên token kém thanh khoản/dễ thao túng. Spec: low_cap/meme hedge disabled. **Học hỏi**: `hedge_allowed_for_position` nên nhận thêm `TokenProfile` và từ chối nếu `profile.hedge_policy == "disabled"`.

### 2.3 Risk profile theo token

- **Major**: Giữ lâu hơn, leverage thấp, spread chặt.
- **Mid/Low/Meme**: Size nhỏ hơn, TP/SL nhanh, timeout ngắn, meme nhỏ nhất và không hedge. **Học hỏi**: Sizing và SL/TP/timeout nên đọc `profile.risk_profile` (max_leverage, risk_per_trade_pct, min_rr, timeout_bars).

### 2.4 Features làm nền cho classification

- Hiện có: price, change_24h, volume_24h, klines (ATR đã dùng ở vài chỗ). Spec thêm: **wick ratio** (noise), **breakout follow-through**, **pump frequency**, **trend cleanliness** → giúp phân biệt major vs meme vs low_cap. **Học hỏi**: Implement từng feature trong `token_features.py` (có thể đơn giản hóa v1), log debug_metrics để sau nâng cấp ngưỡng.

### 2.5 Pipeline rõ ràng

- Spec: “insert before strategy execution” — build features → classify → route → run only allowed strategies. **Học hỏi**: Trong cycle, trước vòng `for symbol, quote`, với mỗi symbol: build features → classify → profile → route; trong vòng chỉ chạy strategies thuộc `route.allowed_strategies`, bỏ qua `route.blocked_strategies`; short/hedge kiểm tra profile.

### 2.6 Journal và phân tích sau

- Spec: Lưu token_type, liquidity_tier, volatility_tier, manipulation_risk, strategy_used, was_strategy_allowed, short_allowed_flag, hedge_allowed_flag. **Học hỏi**: Cho phép đánh giá “setup nào win trên token type nào”, “routing có đúng không”, “short/hedge có bị dùng sai token không”.

### 2.7 Logging có cấu trúc

- TOKEN_CLASSIFIED, STRATEGY_ROUTED, STRATEGY_BLOCKED_BY_PROFILE kèm debug_metrics. **Học hỏi**: Mỗi quyết định routing/block có thể trace lại từ features và config.

---

## 3. Thứ tự triển khai đề xuất (để hoàn thiện tối đa)

| Phase | Nội dung | Lý do ưu tiên |
|-------|----------|----------------|
| **1** | **TokenProfile + token_classifier (đơn giản)** | Nền tảng: chỉ cần token_type (major/large_cap_alt/mid_cap_alt/low_cap/meme) từ rule đơn giản (volume + volatility proxy từ ATR). Chưa cần đủ mọi feature. | Tránh short/hedge trên meme/low_cap ngay. |
| **2** | **Strategy policy registry + strategy_router** | Config mapping token_type → allowed/blocked strategies, shortability, hedge_policy. Router nhận profile → trả allowed_strategies, blocked_strategies, short_policy, hedge_policy. | Pipeline “chỉ chạy strategy được phép” và “short/hedge theo profile”. |
| **3** | **Tích hợp pipeline** | Trong cycle: sau load quotes, với mỗi symbol build profile (features đơn giản → classify) → route; lọc strategies theo route; truyền profile vào risk/short/hedge. | Hành vi thực tế thay đổi theo token. |
| **4** | **Token features mở rộng** | Wick ratio, pump frequency (số lần move lớn trong window), trend cleanliness (persistence từ klines). Dùng cho classifier tinh chỉnh. | Phân loại chính xác hơn (meme vs mid_cap). |
| **5** | **Risk profile theo token_type** | risk_profile trong config (max_leverage, risk_per_trade_pct, min_rr, timeout_bars). Áp vào sizing, SL/TP, max_hold. | Rủi ro phù hợp từng loại token. |
| **6** | **Journal + logging** | Thêm cột journal (token_type, liquidity_tier, volatility_tier, manipulation_risk, short_allowed_flag, hedge_allowed_flag). Log TOKEN_CLASSIFIED, STRATEGY_ROUTED, STRATEGY_BLOCKED_BY_PROFILE. | Audit và học từ dữ liệu. |
| **7** | **Tests** | Classify BTC major; high noise → meme; low liquidity → low_cap; route đúng; block hedge low_cap, block short meme. | Đảm bảo logic không lệch spec. |

---

## 4. Tóm tắt ngắn

- **So với spec**: Dự án chưa có Token Intelligence Layer (không có classification, routing, risk theo token). Short/hedge đang dùng config toàn cục.
- **Học hỏi chính**: (1) Phân loại token và routing strategy theo type; (2) Short/hedge và risk phụ thuộc profile; (3) Features và profile explainable, log đủ; (4) Journal lưu token context để phân tích và học.
- **Làm trước để “thông minh chuyên nghiệp”**: TokenProfile + classifier đơn giản (volume + volatility) → strategy_router + policy registry → tích hợp vào cycle (allowed/blocked + short/hedge theo profile) → risk profile theo type → journal + log → tests.

File spec gốc: `document/token_intelligence_layer_spec.md`.

---

## 5. Đã triển khai (cập nhật)

- **core/intelligence/**: token_profile.py, token_features.py, token_classifier.py, strategy_policy_registry.py, strategy_router.py, intelligence_config.py.
- **config/token_classification.v1.json**, **config/strategy_routing.v1.json**: ngưỡng volume/ATR, pump, wick; per-type allowed/banned, shortability, hedge_policy, short_min_score_override, risk_profile (timeout_bars, risk_per_trade_pct).
- **Pipeline trong cycle**: với mỗi symbol: build_token_features → classify_token → route_for_profile; chỉ chạy strategies trong route.allowed_strategies; risk_per_trade_pct từ profile.risk_profile; timeout_bars áp cho max_hold trong review.
- **Short theo profile**: shortability == "disabled" (meme) thì bỏ qua short; dùng short_min_score_override cho low_cap/major.
- **Hedge theo profile**: trong review, build profile cho pos.symbol; nếu profile.hedge_policy == "disabled" thì không cho hedge.
- **Journal**: token_type, liquidity_tier, volatility_tier, manipulation_risk, was_strategy_allowed, short_allowed_flag, hedge_allowed_flag; ensure_journal_setup_hedge_columns thêm các cột này.
- **Logging**: TOKEN_FEATURES_BUILT, TOKEN_CLASSIFIED, STRATEGY_ROUTED, STRATEGY_BLOCKED_BY_PROFILE, STRATEGY_BLOCKED_BY_PROFILE (short=disabled).
