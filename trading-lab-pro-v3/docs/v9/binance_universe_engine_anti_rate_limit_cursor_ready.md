# Binance Universe Engine + Anti-Rate-Limit Architecture — Cursor-ready Spec

## 1. Mục tiêu tổng quát

Xây một hệ thống **quét toàn bộ thị trường Binance Futures một cách chủ động**, tìm các token đáng trade và **tự động thay thế / bổ sung vào danh sách theo dõi thực thi**, thay vì phụ thuộc vào việc người vận hành phải thêm tay trên dashboard.

Hệ thống mới phải đảm bảo đồng thời 4 mục tiêu:

1. **Check toàn bộ thị trường** để tìm cơ hội đáng trade.
2. **Không đụng rate limit Binance** khi quét rộng.
3. **Tự động tạo execution watchlist động** theo cơ hội thị trường.
4. **Vẫn giữ manual watchlist/dashboard overrides** cho các token cố định mà operator muốn ép giữ lại.

Nói ngắn gọn:

> Hệ thống phải chủ động săn cơ hội trên toàn market, nhưng vẫn cho phép operator ghim một số token cố định trên dashboard, và phải làm việc đó theo kiến trúc tiết kiệm request, có cache, có phân tầng, không quét ngu mỗi cycle.

---

## 2. Bài toán hiện tại

Hiện tại worker có dấu hiệu:

- universe quá hẹp
- execution watchlist chỉ vài symbol
- strategy scope bị khóa thì số candidate càng nghèo
- operator phải thêm token tay trên dashboard
- muốn quét rộng Binance nhưng lo bị API limit

Root problem không chỉ nằm ở strategy gate, mà còn ở lớp đầu vào cơ hội:

- chưa có **market-wide discovery engine** đủ tốt
- chưa có **dynamic watchlist replacement engine**
- chưa có **anti-rate-limit architecture**

---

## 3. Kết quả đích cần đạt

Sau khi triển khai, hệ thống phải hoạt động như sau:

### 3.1. Về discovery
- Có thể quét toàn bộ Binance USDT perpetual futures.
- Tự xác định symbol nào đáng xét cho:
  - mean_reversion
  - trend_following
  - breakout_momentum
  - liquidity_sweep_reversal

### 3.2. Về watchlist
- Tự động build một **dynamic execution watchlist**.
- Có thể **thay thế chủ động** những symbol yếu bằng symbol mới tốt hơn.
- Vẫn cho phép operator ghim token cố định từ dashboard.

### 3.3. Về API safety
- Không rebuild toàn universe mỗi 15 giây.
- Không gọi `ticker/24hr` và `klines` theo kiểu 1 symbol = 1 request liên tục.
- Có cơ chế cache, refresh cadence, priority tiers, hysteresis.

### 3.4. Về explainability
- Mọi symbol được thêm / loại khỏi execution watchlist đều có reason codes.
- Dashboard nhìn được:
  - nguồn symbol là manual hay dynamic
  - tại sao được chọn
  - tại sao bị loại
  - thời điểm refresh gần nhất

---

## 4. Nguyên tắc thiết kế bắt buộc

## 4.1. Tách discovery khỏi execution

**Không được** để worker cycle 15 giây vừa đánh lệnh vừa quét toàn market.

Phải tách làm 2 lớp:

### A. Discovery layer
- quét rộng
- refresh chậm hơn
- xây shortlist động

### B. Execution layer
- chạy nhanh
- chỉ đọc execution watchlist đã được build sẵn
- không gọi scan toàn market mỗi cycle

---

## 4.2. Quét rộng theo tầng, không quét phẳng

Không fetch `klines` cho 100–300 symbol mỗi cycle.

Phải phân tầng:

### Tier 1 — cheap market-wide scan
- dùng endpoint rẻ / bulk
- lấy toàn market nhưng ít dữ liệu

### Tier 2 — selective deep scan
- chỉ scan sâu cho top symbols sau khi qua lọc sơ bộ

### Tier 3 — execution-ready shortlist
- chỉ vài symbol tốt nhất mới vào execution watchlist

---

## 4.3. Manual watchlist là override, không phải nguồn chính duy nhất

Dashboard vẫn cho operator nhập token cố định.
Nhưng dynamic engine phải có quyền:
- thêm symbol mới đáng chú ý
- loại symbol động yếu đi
- giữ manual symbols nếu operator đã ghim

---

## 4.4. Stable but adaptive

Watchlist không được đổi loạn mỗi lần refresh.
Phải có:
- stickiness
- hysteresis
- rank buffer
- minimum hold window cho symbol vừa được shortlist

---

## 5. Kiến trúc tổng thể

```text
Binance Futures full market
        │
        ├── Market discovery scheduler
        │       ├── exchangeInfo cache
        │       ├── 24h ticker bulk scan
        │       └── eligibility filter
        │
        ├── Candidate pre-ranking layer
        │       ├── liquidity rank
        │       ├── volatility rank
        │       ├── movers / extension rank
        │       └── regime-aware prefilter
        │
        ├── Selective deep scan
        │       ├── 1h klines for top shortlist
        │       ├── optional 15m klines for breakout/sweep
        │       └── feature builder
        │
        ├── Strategy fit scoring
        │       ├── MR fit
        │       ├── Trend fit
        │       ├── Breakout fit
        │       └── Sweep fit
        │
        ├── Dynamic watchlist manager
        │       ├── merge manual watchlist
        │       ├── dynamic replacements
        │       ├── sticky retention
        │       └── final execution watchlist
        │
        └── Worker execution cycle
                ├── read current execution watchlist
                ├── evaluate strategies
                └── trade / reject / monitor
```

---

## 6. Anti-rate-limit architecture

## 6.1. Cốt lõi

Muốn quét toàn thị trường mà không đụng limit, phải thiết kế theo nguyên tắc:

> **dùng ít request bulk nhất có thể cho scan rộng, chỉ dùng request nặng cho top shortlist, và tuyệt đối không scan lại toàn market trong every execution cycle.**

---

## 6.2. Request policy bắt buộc

### A. `exchangeInfo`
Chỉ dùng để lấy metadata:
- symbol list
- contract type
- tradable status
- filters

#### Rule
- cache rất lâu: 10–30 phút hoặc lâu hơn
- không được gọi mỗi cycle

### B. `ticker/24hr`
Dùng làm lớp scan rộng rẻ.

#### Rule
- ưu tiên endpoint bulk trả toàn bộ symbol nếu có thể
- refresh mỗi 60–180 giây
- không gọi từng symbol riêng lẻ cho market-wide discovery

### C. `klines`
Là endpoint đắt hơn, chỉ dùng cho deep scan.

#### Rule
- chỉ gọi cho top shortlist sau pre-ranking
- không gọi cho toàn market
- 1h klines là lớp chính
- 15m chỉ dùng cho subset cần breakout/sweep analysis

### D. Account / order endpoints
- `positionRisk`
- `balance`
- `order`

#### Rule
- thuộc execution layer, không được trộn lẫn với discovery refresh toàn market

---

## 6.3. Refresh cadence đề xuất

### Discovery refresh
- mỗi 120–180 giây

### Execution cycle
- mỗi 10–20 giây

### Deep scan refresh
- mỗi 60–180 giây tùy feature set

### Metadata refresh
- mỗi 15–60 phút

---

## 6.4. 3 tầng quét bắt buộc

## Tầng 1 — Full market cheap scan

### Mục tiêu
Lấy toàn market với chi phí request thấp nhất.

### Dữ liệu dùng
- exchangeInfo cached
- bulk 24h ticker

### Output
Danh sách symbol đủ điều kiện sơ bộ, ví dụ:
- USDT perpetual
- volume đủ lớn
- không denylist
- đang active

### Không làm ở tầng này
- không lấy klines cho toàn market
- không tính feature nặng

---

## Tầng 2 — Pre-ranking

### Mục tiêu
Rút toàn market xuống top shortlist nhỏ hơn.

### Logic gợi ý
Scoring sơ bộ dựa trên:
- volume_24h_usd
- change_24h_pct_abs
- notional rank
- liquidity sanity
- extreme move flags

### Output
Ví dụ:
- top 40 theo volatility + liquidity
- top 20 oversold candidates
- top 20 trend candidates
- top 20 breakout pressure candidates (sơ bộ)

---

## Tầng 3 — Selective deep scan

### Mục tiêu
Chỉ scan sâu các symbol đáng giá.

### Dữ liệu dùng
- 1h klines cho top ~20–40
- optional 15m klines cho top ~10–20 cần breakout/sweep

### Output
Feature đầy đủ để build strategy fit score.

---

## 6.5. Cache design

### File / module
- `core/universe/cache.py`

### Cache buckets đề xuất

#### Metadata cache
- key: `exchange_info`
- TTL: 1800s

#### Market ticker cache
- key: `binance_24h_ticker_all`
- TTL: 120s

#### Klines cache
- key: `klines:{symbol}:{interval}:{limit}`
- TTL:
  - 1h: 60–180s
  - 15m: 30–120s

#### Universe snapshot cache
- key: `universe_snapshot_current`
- TTL: tới lần refresh tiếp theo

### Rule
- execution cycle chỉ đọc cache / snapshot hiện tại
- discovery scheduler mới là nơi được quyền refresh cache

---

## 6.6. Rate budget manager

### Mục tiêu
Hệ thống phải tự biết mình đang tiêu thụ request thế nào.

### File mới
- `core/universe/rate_budget.py`

### Chức năng
- track request counters theo endpoint class
- ước lượng cost theo cycle / refresh
- nếu budget căng thì degrade gracefully:
  - giảm số symbol deep scan
  - bỏ 15m scan
  - kéo giãn refresh interval

### Chế độ degrade gợi ý

#### Level 0 — normal
- full discovery cadence
- full deep scan shortlist

#### Level 1 — conservative
- giảm top shortlist scan sâu
- giữ 1h, tắt 15m cho phần ít ưu tiên

#### Level 2 — protection
- chỉ refresh universe thưa hơn
- execution cycle tiếp tục dùng snapshot cũ

---

## 7. Dynamic watchlist manager

## 7.1. Mục tiêu

Tạo cơ chế để hệ thống **chủ động thêm/bớt token trong execution watchlist**, thay vì operator phải cập nhật tay trên dashboard.

### Nhưng vẫn phải hỗ trợ
- dashboard thêm token cố định
- token cố định được ghim nếu operator muốn

---

## 7.2. Hai loại watchlist

### A. Manual pinned watchlist
Do operator nhập từ dashboard.

Có các chế độ:
- `pinned_always_include`
- `pinned_prefer_include`
- `normal_manual`

### B. Dynamic watchlist
Do Universe Engine tự build.

---

## 7.3. Merge policy

### Manual pinned
- luôn giữ nếu symbol eligible/tradable

### Manual normal
- ưu tiên giữ, nhưng có thể bị loại nếu execution watchlist full và score quá thấp so với dynamic candidates mạnh hơn, tùy config

### Dynamic
- được thay thế tự động theo score và hysteresis rules

---

## 7.4. Cơ chế thay thế chủ động

### Ý tưởng
Nếu execution watchlist đầy, hệ thống phải biết:
- symbol nào đang yếu, nên rời watchlist
- symbol nào mới mạnh hơn, đáng vào thay thế

### Rule gợi ý
Một dynamic symbol bị loại khi:
- fit score rớt dưới threshold
- hoặc rớt quá xa khỏi rank buffer
- hoặc không còn phù hợp với strategy scope hiện tại
- hoặc liquidity deteriorates mạnh

Một symbol mới được thêm khi:
- fit score vượt threshold
- rank nằm trong top entry zone
- không vi phạm denylist / cooldown universe-level

---

## 7.5. Hysteresis / stickiness

### Bắt buộc để tránh watchlist nhảy loạn

#### Entry rule
- vào watchlist nếu nằm trong top 10

#### Exit rule
- chỉ bị loại nếu rớt dưới top 15

hoặc:
- phải yếu liên tiếp N refresh mới bị loại

### Minimum holding window cho watchlist slot
- ví dụ 2–3 discovery refresh

---

## 8. Strategy-aware universe

## 8.1. Universe không dùng chung một logic cho mọi strategy

Cần build fit score riêng cho:
- `mean_reversion`
- `trend_following`
- `breakout_momentum`
- `liquidity_sweep_reversal`

### Vì sao?
Một token rất tốt cho trend có thể hoàn toàn không tốt cho MR.

---

## 8.2. Mean Reversion discovery logic

### Tìm symbol có:
- negative 24h extension lớn
- ATR đủ lớn để có biên hồi
- liquidity tốt
- dấu hiệu reversal probe sơ bộ
- không cần full confirmation ở discovery layer

### Discovery reason codes
- `MR_LARGE_NEGATIVE_24H`
- `MR_DEEP_EXTENSION`
- `MR_REVERSAL_PROBE`
- `MR_GOOD_LIQUIDITY`

---

## 8.3. Trend discovery logic

### Tìm symbol có:
- xu hướng rõ
- EMA slope tốt
- persistence cao
- volume ổn

### Reason codes
- `TREND_PERSISTENT_DIRECTION`
- `TREND_EMA_SLOPE_STRONG`
- `TREND_CONTINUATION_FRIENDLY`

---

## 8.4. Breakout discovery logic

### Tìm symbol có:
- nén biên độ
- breakout pressure
- volume supportive

### Reason codes
- `BREAKOUT_COMPRESSION`
- `BREAKOUT_PRESSURE_BUILDING`
- `BREAKOUT_VOLUME_READY`

---

## 8.5. Sweep reversal discovery logic

### Tìm symbol có:
- wick anomaly
- reclaim behavior
- stop-hunt shape

### Reason codes
- `SWEEP_LONG_LOWER_WICK`
- `SWEEP_RECLAIM_PRESENT`
- `SWEEP_LIQUIDITY_GOOD`

---

## 9. Dashboard behavior

## 9.1. Dashboard vẫn cho nhập token cố định

Cần hỗ trợ UI để operator:
- nhập danh sách token cố định
- chọn chế độ ghim:
  - always include
  - prefer include
  - normal

## 9.2. Dashboard hiển thị rõ nguồn symbol

Mỗi symbol trong execution watchlist cần có:
- `source = manual / dynamic / manual+dynamic`
- `pinned = true/false`
- `selected_reason_codes`
- `last_refresh_ts`

## 9.3. Dashboard phải có section mới

### A. Universe summary
- tổng số symbol futures scan được
- số eligible
- số deep-scanned
- số symbol trong execution watchlist
- age của snapshot hiện tại

### B. Dynamic shortlist by strategy
- top MR
- top Trend
- top Breakout
- top Sweep

### C. Execution watchlist final
- rank
- source
- pinned
- primary strategy hint
- score
- reasons

### D. Excluded reasons summary
- low volume
- denylist
- not perpetual
- no score threshold

---

## 10. Module design

## 10.1. New files

- `core/universe/binance_universe_loader.py`
- `core/universe/cache.py`
- `core/universe/rate_budget.py`
- `core/universe/eligibility.py`
- `core/universe/pre_rank.py`
- `core/universe/feature_builder.py`
- `core/universe/strategy_fit.py`
- `core/universe/watchlist_manager.py`
- `core/universe/service.py`
- `core/observability/universe_events.py`
- `scripts/report_universe.py`
- `config/universe.active.json`

## 10.2. Updated files

- `apps/worker/runner.py`
- `core/orchestration/cycle.py`
- `apps/dashboard/app.py`
- config loader area

---

## 11. Service responsibilities

## 11.1. `binance_universe_loader.py`

Chịu trách nhiệm:
- fetch exchangeInfo
- fetch bulk 24h ticker
- normalize symbol rows

## 11.2. `eligibility.py`

Chịu trách nhiệm:
- hard filters
- soft flags
- reason codes

## 11.3. `pre_rank.py`

Chịu trách nhiệm:
- scoring sơ bộ rẻ
- cắt universe từ toàn market xuống shortlist quét sâu

## 11.4. `feature_builder.py`

Chịu trách nhiệm:
- build feature từ klines / ticker cho top shortlist

## 11.5. `strategy_fit.py`

Chịu trách nhiệm:
- score riêng cho từng strategy
- reason codes theo strategy

## 11.6. `watchlist_manager.py`

Chịu trách nhiệm:
- merge manual + dynamic
- replacement logic
- hysteresis / sticky retention
- build final execution watchlist

## 11.7. `rate_budget.py`

Chịu trách nhiệm:
- monitor request usage
- degrade scan depth khi budget căng

## 11.8. `service.py`

Entry point chính:
- refresh universe snapshot
- publish execution watchlist current
- expose diagnostics cho dashboard / CLI / worker

---

## 12. Data flow chi tiết

## 12.1. Discovery scheduler flow

```text
1. Load cached exchangeInfo or refresh if expired
2. Load bulk 24h ticker
3. Build full eligible market rows
4. Pre-rank by liquidity + volatility + extension
5. Select top candidates for deep scan
6. Fetch klines only for selected candidates
7. Build market features
8. Score per strategy
9. Build dynamic watchlist
10. Merge with manual pinned/manual normal
11. Apply hysteresis / replacement policy
12. Save current universe snapshot
13. Expose final execution watchlist
```

## 12.2. Worker execution flow

```text
1. Read current execution watchlist snapshot
2. Evaluate strategies only on those symbols
3. Open/reject/manage positions
4. Do not rebuild market-wide universe inside execution loop
```

---

## 13. Config đề xuất

### File: `config/universe.active.json`

```json
{
  "version": 1,
  "enabled": true,
  "quote_asset": "USDT",
  "perpetual_only": true,
  "min_volume_24h_usd": 15000000,
  "refresh_seconds": 180,
  "ticker_bulk_ttl_seconds": 120,
  "exchange_info_ttl_seconds": 1800,
  "kline_1h_ttl_seconds": 120,
  "kline_15m_ttl_seconds": 60,
  "max_pre_rank_symbols": 50,
  "max_deep_scan_symbols": 24,
  "max_deep_scan_symbols_breakout_15m": 12,
  "max_execution_watchlist": 20,
  "manual_watchlist_always_include_if_eligible": true,
  "manual_watchlist_modes_enabled": true,
  "dynamic_shortlist_enabled": true,
  "sticky_hold_refreshes": 3,
  "entry_rank_threshold": 10,
  "exit_rank_threshold": 15,
  "rate_budget_degrade_enabled": true,
  "symbol_denylist": [],
  "strategy_score_thresholds": {
    "mean_reversion": 0.45,
    "trend_following": 0.50,
    "breakout_momentum": 0.50,
    "liquidity_sweep_reversal": 0.48
  },
  "dynamic_shortlist_per_strategy": {
    "mean_reversion": 8,
    "trend_following": 8,
    "breakout_momentum": 8,
    "liquidity_sweep_reversal": 5
  }
}
```

---

## 14. Manual watchlist / dashboard overrides

## 14.1. Dashboard input model

Dashboard phải cho operator nhập token cố định với mode:

```python
{
  "symbol": "TAO",
  "mode": "always_include"
}
```

Các mode:
- `always_include`
- `prefer_include`
- `normal`

## 14.2. Semantics

### always_include
- giữ trong execution watchlist nếu symbol tradable/eligible
- chỉ loại nếu có hard fail như delist / not tradable

### prefer_include
- ưu tiên giữ, nhưng có thể bị loại nếu cấu hình cho phép và score quá yếu trong thời gian dài

### normal
- xử lý gần giống dynamic nhưng có boost nhẹ vì operator quan tâm

---

## 15. Reason-code driven explainability

Mọi selection decision phải có reason codes.

### Selected reason codes ví dụ
- `HIGH_VOLUME_24H`
- `TOP_VOLATILITY_RANK`
- `MR_DEEP_EXTENSION`
- `TREND_PERSISTENT_DIRECTION`
- `BREAKOUT_PRESSURE_BUILDING`
- `PINNED_BY_OPERATOR`

### Excluded reason codes ví dụ
- `LOW_VOLUME_24H`
- `NOT_USDT_PERPETUAL`
- `NO_STRATEGY_SCORE_ABOVE_THRESHOLD`
- `DROPPED_BY_HYSTERESIS_EXIT`
- `DENYLISTED_SYMBOL`

---

## 16. Fallback behavior

Nếu universe engine lỗi hoặc Binance discovery fetch lỗi:

- worker không được chết
- fallback về manual watchlist cũ
- dashboard phải hiện warning `Universe engine degraded / fallback mode`

### Fallback levels

#### Level A
- dùng snapshot cũ còn hạn

#### Level B
- dùng snapshot cũ dù stale nhưng vẫn tốt hơn rỗng

#### Level C
- fallback manual watchlist only

---

## 17. Anti-limit operational rules

### Rule 1
Không gọi market-wide discovery trong every execution cycle.

### Rule 2
Không fetch `klines` cho toàn bộ Binance Futures.

### Rule 3
Phải dùng bulk ticker thay vì ticker từng symbol cho full scan.

### Rule 4
Phải có TTL rõ ràng cho từng loại dữ liệu.

### Rule 5
Nếu request budget căng, giảm scan depth trước khi giảm execution reliability.

### Rule 6
Execution cycle được ưu tiên hơn discovery refresh.

### Rule 7
Nếu budget căng, tiếp tục trade bằng snapshot hiện có thay vì cố refresh toàn market.

---

## 18. Implementation phases

## Phase 1 — Anti-limit foundation + dynamic replacement MVP

### Mục tiêu
Nhanh chóng có universe động mà không đụng limit.

### Việc làm
1. Loader bulk exchangeInfo + bulk ticker.
2. Eligibility filters.
3. Simple pre-rank by volume + abs(24h move).
4. Deep scan top N bằng 1h klines.
5. Dynamic watchlist manager + merge manual pinned.
6. Dashboard summary + final execution watchlist.

### Acceptance
- hệ không còn phụ thuộc hoàn toàn vào manual watchlist
- execution watchlist được làm mới tự động
- không rebuild toàn market mỗi cycle

---

## Phase 2 — Strategy-aware fit scoring

### Mục tiêu
Có shortlist riêng theo strategy.

### Việc làm
1. Build full feature builder.
2. Add MR / trend / breakout / sweep scorers.
3. Add strategy tables trong dashboard.
4. Add reason codes theo strategy.

---

## Phase 3 — Stability + rate-budget degradation

### Mục tiêu
Ổn định hơn và an toàn hơn với API.

### Việc làm
1. Add hysteresis / sticky hold.
2. Add rank buffer entry/exit.
3. Add rate budget manager + degrade modes.
4. Add stale snapshot fallback.

---

## Phase 4 — Portfolio-aware universe

### Mục tiêu
Universe không chỉ nhiều mà còn đa dạng, hữu ích cho danh mục.

### Việc làm
1. diversity control
2. cluster awareness
3. symbol concentration limits

---

## 19. Test plan

## Unit tests
- exchangeInfo cache hoạt động đúng
- bulk ticker parsing đúng
- eligibility filters đúng
- pre-rank đúng
- watchlist replacement logic đúng
- manual pinned merge đúng
- hysteresis entry/exit đúng
- rate budget degrade đúng

## Integration tests
- discovery scheduler build snapshot thành công
- worker đọc execution watchlist snapshot thành công
- fallback về manual watchlist khi discovery fail
- dashboard render universe summary + final execution watchlist

## Regression tests
- flow manual watchlist cũ không bị phá
- strategy evaluation cũ vẫn hoạt động trên execution symbols mới

---

## 20. Prompt giao cho Cursor

```md
Build a Binance Futures market-wide Universe Engine with anti-rate-limit architecture for Trading Lab.

Main goals:
1. The system must scan the whole Binance Futures market to discover tradable opportunities.
2. It must automatically build and maintain a dynamic execution watchlist instead of relying only on manual dashboard updates.
3. It must still support manual pinned symbols entered from the dashboard.
4. It must avoid Binance API rate-limit problems by separating market discovery from execution and using cache + bulk endpoints + selective deep scan.

Functional requirements:
- Scan Binance USDT perpetual futures market-wide.
- Use exchangeInfo cache and bulk 24h ticker scan for cheap discovery.
- Use eligibility filters before deep scanning.
- Use pre-ranking to reduce the market to a smaller deep-scan shortlist.
- Fetch klines only for shortlisted symbols, not for the full market.
- Build dynamic watchlist and replace weak symbols with stronger new ones automatically.
- Support manual watchlist modes: always_include, prefer_include, normal.
- Provide source attribution for every symbol: manual, dynamic, or both.
- Add hysteresis / stickiness so the execution watchlist does not reshuffle too often.
- Add rate budget manager and degrade scan depth if request pressure is high.
- Keep execution cycle independent from market-wide refresh.
- Preserve fallback to manual-watchlist-only mode if universe engine fails.

Dashboard requirements:
- Show universe summary, eligible symbols, deep-scanned symbols, dynamic shortlist by strategy, final execution watchlist, and excluded reasons.
- Show whether a symbol is pinned by operator or added dynamically.

Implementation constraints:
- Do not rebuild the full universe every 15-second worker cycle.
- Do not fetch klines for the entire Binance market.
- Prefer bulk endpoints for full-market scans.
- Keep the system explainable with reason codes.
- Preserve backward compatibility.
```

---

## 21. Kết luận vận hành

Hệ thống cần chuyển từ mô hình:

- operator tự nhập token trên dashboard
- worker chỉ nhìn một universe hẹp
- muốn có lệnh phải nới gate

sang mô hình:

- engine quét toàn bộ thị trường một cách tiết kiệm request
- tự tìm token đáng trade
- tự bổ sung / thay thế token trong execution watchlist
- dashboard chỉ còn là nơi override, pin, giám sát
- worker đánh trên watchlist động đã được build sẵn

Đây mới là mô hình đúng cho một bot giao dịch chủ động, có khả năng tự săn cơ hội mà không bị kẹt vì manual watchlist quá nghèo.

