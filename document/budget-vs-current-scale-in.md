# So sánh Spec Smart Scale-In (document/budget) với hệ thống hiện tại

## Tóm tắt

- **Hiện tại:** Quyết định "có được đánh thêm vào vị thế" chỉ dựa trên **số lệnh (count)** trên symbol: `count_open_for_symbol < max_per_symbol`. Với Binance Futures, `max_per_symbol` bị ép = 1 nên **không bao giờ** add. Không có tiêu chí exposure, risk, chất lượng tín hiệu, tuổi position, PnL.
- **Spec budget:** Cho phép đánh thêm dựa trên **nhiều tiêu chí**: risk/exposure, số lần scale-in, chất lượng tín hiệu, tuổi position, PnL, regime, giá, trạng thái thoát lệnh, v.v. Scale-in là **tăng size** vị thế hiện có (1 logical position/symbol/side), không tạo position record mới.

---

## 1. Những điểm đã phù hợp / có thể tái sử dụng

| Spec / Khái niệm | Hiện trạng | Ghi chú |
|------------------|------------|--------|
| **1 symbol, 1 logical position mỗi side (Binance)** | Code đang ép `max_per_symbol = 1` cho BinanceFuturesExecutor | Khớp ý tưởng “không tạo nhiều position riêng”; cần chuyển từ “chặn hẳn” sang “1 position + cho phép scale-in (tăng size)”. |
| **Entry zone (giá trong vùng đẹp)** | `entry_zone_pct` trong config và cycle (khi `max_per_symbol >= 2`) | Đã có; cần đưa vào scale-in engine thay vì gắn với count. |
| **Min add distance (không add quá sát entry cũ)** | `min_add_distance_pct` trong config và cycle | Đã có; dùng lại trong scale-in. |
| **Add only different strategy (tùy chọn)** | `add_only_different_strategy` trong config và cycle | Đã có; spec còn cho phép “same strategy if score improves” — chưa có. |
| **Regime** | `regime` từ `derive_regime(quote...)`, truyền vào strategy | Có dữ liệu; chưa dùng để chặn scale-in theo `allowed_regimes` / `blocked_regimes`. |
| **Strategy name trên position & signal** | `Position.strategy_name`, `StrategySignal.strategy_name` | Đủ để áp dụng rule strategy. |
| **Entry / SL / TP** | Có trên Position và StrategySignal | Đủ để tính risk, distance to SL, entry zone. |
| **Risk engine (size cho 1 lệnh)** | `RiskEngine.assess(signal, available_cash, open_positions, ...)` | Có; chưa có **symbol exposure / symbol risk** hay **risk sau khi add**. |
| **Portfolio / capital** | Portfolio.capital_usd, cash | Có thể dùng cho giới hạn % equity. |

---

## 2. Danh sách công việc cần cải tiến

### 2.1. Kiến trúc & luồng (thay “count” bằng “scale-in evaluation”)

| # | Công việc | Mô tả ngắn |
|---|-----------|------------|
| 1 | **Tách luồng “đã có position cùng chiều”** | Khi đã có position cùng (symbol, side): không quyết định bằng `count_open_for_symbol < max_per_symbol` nữa; gọi **Scale-In Engine** để trả về ADD_TO_POSITION / HOLD_EXISTING / REJECT_SCALE_IN. |
| 2 | **Module Scale-In Engine** | Thêm `core/position/scale_in_engine.py` (và có thể `scale_in_models.py`) triển khai đánh giá theo thứ tự: risk/exposure → trạng thái position → tín hiệu → điều kiện add → tính size add. |
| 3 | **Binance: add = tăng size, không tạo position mới** | Khi quyết định ADD_TO_POSITION: với Binance Futures không tạo Position record mới; gửi thêm order cùng chiều để tăng size, cập nhật position hiện tại (qty, entry trung bình). |

### 2.2. Dữ liệu Position & Signal

| # | Công việc | Mô tả ngắn |
|---|-----------|------------|
| 4 | **Position: scale_in_count, initial_entry_price** | Model Position cần thêm `scale_in_count` (số lần đã add), `initial_entry_price` (entry lần đầu) để so với max_scale_in_times và rule giá. |
| 5 | **Position: unrealized_pnl (hoặc tính từ mark)** | Cần có unrealized PnL (từ mark price) để rule “chỉ scale-in khi PnL >= 0” (allow_scale_in_when_pnl_negative = false). |
| 6 | **Signal: quality_score & freshness** | StrategySignal (hoặc layer trên) cần `quality_score` và `created_at` (hoặc timestamp) để so với `min_signal_score_to_scale_in`, `min_confidence_to_scale_in`, `require_signal_freshness_seconds`. |
| 7 | **ScaleInDecision dataclass** | Thêm model/quy ước: action (ADD_TO_POSITION / HOLD_EXISTING / REJECT_SCALE_IN), reason, add_qty, add_notional, expected_avg_entry, risk_snapshot (optional). |

### 2.3. Risk & Exposure theo symbol

| # | Công việc | Mô tả ngắn |
|---|-----------|------------|
| 8 | **Symbol exposure / notional** | Tính tổng notional (và nếu có margin) theo symbol; so với `max_symbol_exposure_pct_of_equity`, `max_symbol_margin_pct_of_equity`, `max_total_position_notional_usd`. |
| 9 | **Symbol risk (risk USD trên symbol)** | Tính risk hiện tại trên symbol (từ position size & stop); so với `max_symbol_risk_pct_of_equity`. Chặn add nếu sau khi add vượt ngưỡng. |
| 10 | **Portfolio risk cap** | Đảm bảo tổng risk toàn portfolio (sau add) không vượt `max_portfolio_risk_pct_of_equity`. |
| 11 | **Risk-based add size** | Tính size add: usable_risk = min(room symbol risk, room portfolio risk); raw_add_notional = usable_risk / stop_distance_pct; clamp bởi min/max_add_notional_usd và ladder_multipliers / score_weighted. |

### 2.4. Config scale-in

| # | Công việc | Mô tả ngắn |
|---|-----------|------------|
| 12 | **Config scale_in (bật/tắt, số lần add, tuổi position)** | Thêm (hoặc map) config: `scale_in.enabled`, `allow_same_symbol_scale_in`, `max_scale_in_times`, `max_total_entries_per_position`, `min_position_age_seconds`, `max_position_age_hours`, cooldown. |
| 13 | **Config scale_in_risk** | Thêm config: max_symbol_exposure_pct_of_equity, max_symbol_margin_pct_of_equity, max_symbol_risk_pct_of_equity, max_portfolio_risk_pct_of_equity, min/max_add_notional_usd, max_total_position_notional_usd. |
| 14 | **Config scale_in_price_rules** | Dùng lại entry_zone_pct, min_add_distance_pct; thêm max_chase_distance, allow_breakout_add, breakout_add_buffer_pct nếu cần. |
| 15 | **Config scale_in_position_rules** | reject_if_reduce_only_pending, reject_if_close_signal_active, reject_if_stoploss_too_close (min_remaining_distance_to_sl_pct), reject_if_liquidation_distance_pct_below. |
| 16 | **Config scale_in_strategy_rules** | allowed_regimes, blocked_regimes, require_htf_alignment, allow_same_strategy_if_score_improves_by. |
| 17 | **Config scale_in_sizing** | mode (risk_based), ladder_multipliers, score_weighted, volatility_adjusted. |

### 2.5. Điều kiện từ chối scale-in (theo spec)

| # | Công việc | Mô tả ngắn |
|---|-----------|------------|
| 18 | **Reject: đã đủ số lần scale-in** | position.scale_in_count >= max_scale_in_times (hoặc tổng entries >= max_total_entries_per_position). |
| 19 | **Reject: position quá mới / quá cũ** | position_age_seconds < min_position_age_seconds hoặc position_age_hours > max_position_age_hours. |
| 20 | **Reject: đang thoát / SL quá gần** | Có close signal, hoặc reduce-only pending, hoặc khoảng cách từ giá hiện tại tới SL < min_remaining_distance_to_sl_pct. |
| 21 | **Reject: signal yếu / cũ** | quality_score < min_signal_score_to_scale_in, confidence < min_confidence_to_scale_in, hoặc signal cũ hơn require_signal_freshness_seconds. |
| 22 | **Reject: regime không cho phép** | regime thuộc blocked_regimes hoặc không thuộc allowed_regimes; hoặc không thỏa require_htf_alignment / same_direction_bias. |
| 23 | **Reject: PnL âm (trừ khi bật recovery)** | unrealized_pnl < 0 và allow_scale_in_when_pnl_negative = false. |
| 24 | **Reject: vượt risk/exposure sau add** | Sau khi tính add size, kiểm tra symbol/portfolio risk và exposure không vượt ngưỡng. |

### 2.6. Execution & Position manager

| # | Công việc | Mô tả ngắn |
|---|-----------|------------|
| 25 | **Binance executor: lệnh add (tăng size)** | Hàm/API gửi order cùng chiều để tăng size position hiện có; không tạo Position mới. Cập nhật position: quantity, entry_price (avg), scale_in_count, updated_at. |
| 26 | **Position manager / DB** | Khi add fill: cập nhật 1 Position (qty, entry_price), ghi Trade với action = "add" hoặc "scale_in"; không tạo Position mới. |
| 27 | **TP/SL sau add (tùy chọn)** | Spec khuyến nghị sau scale-in: giữ structural stop, tính lại risk amount, R multiple, partial TP; có thể làm ở phase 2. |

### 2.7. Journal & logging

| # | Công việc | Mô tả ngắn |
|---|-----------|------------|
| 28 | **Log scale_in_decision** | Mỗi lần đánh giá scale-in: log event (pass/reject), symbol, side, action, reason, existing_qty/entry, add_qty/notional, signal score/strategy, scale_in_count, risk snapshot. |
| 29 | **Metric theo dõi** | Số tín hiệu scale-in được xét, tỷ lệ pass/reject, lý do reject phổ biến, PnL trade có scale-in vs không (sau rollout). |

### 2.8. Test & rollout

| # | Công việc | Mô tả ngắn |
|---|-----------|------------|
| 30 | **Unit / integration test scale-in** | Test: add khi đủ điều kiện; reject do max scale-in, negative PnL, risk limit, giá quá sát entry, pending exit, signal cũ/yếu. |
| 31 | **Rollout từng giai đoạn** | Giai đoạn 1: chỉ add khi PnL >= 0, max 1 lần add, risk-based size; sau đó mở rộng max_scale_in_times, breakout add, score-weighted sizing. |

---

## 3. Bảng ánh xạ nhanh: Spec → Hiện tại

| Spec | Hiện tại | Hành động |
|------|----------|-----------|
| Quản lý theo exposure / risk / quality | Chỉ theo count (max_per_symbol) | Thêm symbol exposure & risk; scale-in engine dùng quality + risk. |
| scale_in_count trên position | Không có | Thêm field; tăng khi add. |
| max_scale_in_times | Không có | Config + check trong engine. |
| Chỉ add khi PnL >= 0 (mặc định) | Không có | Lấy unrealized PnL; check trong engine. |
| Signal quality_score, freshness | Chỉ confidence | Thêm quality_score và created_at (hoặc tương đương). |
| Regime allowed/blocked | Có regime, chưa dùng cho add | Dùng trong scale_in_strategy_rules. |
| Risk/exposure limit theo symbol | Không có | Thêm symbol_exposure_manager hoặc logic trong risk/scale_in. |
| Add = tăng size (Binance) | Add = mở position thứ 2 (bị tắt với Binance) | Đổi sang: 1 position, add order tăng size, cập nhật record. |
| Entry zone, min add distance | Có trong cycle (khi max_per_symbol>=2) | Chuyển vào scale-in engine; bỏ phụ thuộc count. |

---

## 4. Triển khai đã làm (theo danh sách)

- **Config:** `config/scale_in.v1.json` + `core/position/scale_in_config.py` (load_scale_in_config).
- **Models:** `core/position/scale_in_models.py` (ScaleInAction, ScaleInDecision); Position thêm `scale_in_count`, `initial_entry_price`; StrategySignal thêm `quality_score`, `created_at` (optional).
- **Engine:** `core/position/scale_in_engine.py` (ScaleInEngine.evaluate: risk/exposure, tuổi position, signal score/freshness, regime, PnL, entry zone, min distance, strategy rules, risk-based add size, ladder/score-weighted).
- **Executor:** `core/execution/binance_futures.py` — add_to_position(); open_position set scale_in_count=0, initial_entry_price=avg_price.
- **Cycle:** Khi có đúng 1 position cùng (symbol, side) và Binance + scale_in enabled → gọi ScaleInEngine; nếu ADD_TO_POSITION thì add_to_position, log SCALE_IN_DECISION, trả về scale_ins_done.
- **Migration:** `scripts/migrate_scale_in_columns.py` (thêm cột positions nếu chưa có).
- **Test:** `tests/test_scale_in_engine.py` (reject disabled, max_scale_in, negative_pnl, opposite_side).

---

## 5. Kết luận

- **Phù hợp với hệ thống hiện tại:** Ý tưởng 1 position/symbol/side trên Binance, các tham số entry_zone_pct, min_add_distance_pct, add_only_different_strategy, và dữ liệu regime/strategy_name/entry/SL/TP. Có thể tái sử dụng.
- **Cần cải tiến:** Bỏ quyết định theo **số lệnh count**; thay bằng **Scale-In Engine** đánh giá theo risk, exposure, số lần add, chất lượng tín hiệu, tuổi position, PnL, regime, giá, trạng thái thoát. Bổ sung model (scale_in_count, ScaleInDecision), config đầy đủ, symbol exposure/risk, và execution add-as-increase-size trên Binance. Danh sách 31 công việc trên là bản rút gọn để triển khai theo spec `document/budget`.
