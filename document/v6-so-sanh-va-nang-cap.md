# So sánh v6_2 + v_6_smart_short_hedge_spec với bản hiện tại

## 1. Tổng quan

| Hạng mục | Spec v6 (v6_2 + spec) | Bản hiện tại | Cần làm |
|----------|------------------------|--------------|---------|
| **Smart Short Engine** | Module `core/strategies/short/` với 3 setup (Pump Exhaustion, Bull Trap, Trend Pullback), scoring, filters, entry planner, exit manager | Chỉ có 1 strategy short đơn giản (`liquidity_sweep_reversal`) trong implementations, không có confirmation/pattern | **Thêm module short/** + config + tích hợp cycle |
| **Conditional Hedge** | Module `core/hedge/` — chỉ hedge khi in profit hoặc MTF rõ; sizing 20–50%; unwind logic | Không có hedge engine; chỉ có sync Binance hedge mode | **Thêm module hedge/** + config + tích hợp review |
| **Decision layer (có vị thế)** | Thứ tự: HOLD → REDUCE → CLOSE → HEDGE (chỉ khi hợp lệ) | Có proactive exit (CLOSE/PARTIAL_TP/MOVE_SL), chưa có lớp quyết định HOLD/REDUCE/CLOSE/HEDGE rõ ràng | **Thêm decision layer** trước khi gọi proactive/hedge |
| **Config** | `short_strategy.v1.json`, `hedge_strategy.v1.json` | Chưa có | **Tạo 2 file config** |
| **Journal/Log** | Ghi setup_type, score, RR (short); hedge reason, ratio, PnL impact | Journal có entry/context; chưa field riêng cho short setup / hedge | Có thể bổ sung sau |
| **Tests** | Test short hợp lệ/từ chối; hedge khi profit/reject khi loss; unwind | Chưa có test cho short/hedge | Có thể bổ sung sau |

## 2. Chi tiết so sánh

### 2.1 Smart Short

- **Spec:** Short có xác nhận (context → setup → confirmation → risk → execution). 3 setup: Pump Exhaustion, Bull Trap, Trend Pullback. Output: setup_type, entry, SL, take_profit_levels, confidence_score, reasons, invalidation_reason.
- **Hiện tại:** Signal short từ `LiquiditySweepReversalStrategy` (chỉ dựa trên change_24h + regime), không dùng nến/pattern, không scoring/filter riêng.
- **Nâng cấp:** Tạo `core/strategies/short/` với `short_signal_engine`, `short_patterns`, `short_scoring`, `short_filters`, `short_entry_planner`, `short_exit_manager`; config `short_strategy.v1.json`; trong cycle chạy short engine theo symbol (có klines), convert ShortSignal → StrategySignal và đi chung luồng risk/sizing/execute.

### 2.2 Conditional Hedge

- **Spec:** Hedge chỉ khi (A) đã có profit hoặc (B) multi-timeframe rõ. Cấm hedge khi position đang lỗ / không có plan unwind. Sizing 20–50% main position. Lifecycle: reason, invalidation, target, max duration, unwind khi pullback kết thúc hoặc timeout.
- **Hiện tại:** Không có hedge decision/sizer/unwind; chỉ có logic đồng bộ vị thế Binance (hedge mode).
- **Nâng cấp:** Tạo `core/hedge/` với `hedge_decision_engine`, `hedge_sizer`, `hedge_executor`, `hedge_unwind_engine`, `hedge_rules`; config `hedge_strategy.v1.json`; trong review positions: sau decision layer, nếu quyết định HEDGE_PARTIAL và thỏa điều kiện thì gọi hedge engine.

### 2.3 Decision layer (khi đang có vị thế)

- **Spec:** Ưu tiên 1) HOLD 2) REDUCE 3) CLOSE 4) HEDGE (chỉ nếu valid).
- **Hiện tại:** `review_positions_and_act` có proactive exit (evaluate_position → PROACTIVE_CLOSE/PARTIAL_TP/MOVE_SL) và suggest_sl_tp_update; chưa có bước “quyết định hành động” HOLD/REDUCE/CLOSE/HEDGE rõ ràng.
- **Nâng cấp:** Trong review: trước proactive exit, thêm bước position decision (hoặc tích hợp): xác định action = HOLD | REDUCE | CLOSE | HEDGE_PARTIAL; chỉ khi HEDGE_PARTIAL và rules cho phép mới gọi hedge engine; REDUCE/CLOSE đi qua execution hiện có (partial/close).

## 3. Thứ tự triển khai đã thực hiện

1. **So sánh và doc** (file này) — xong.
2. **Smart Short Engine** — module `core/strategies/short/` + `config/short_strategy.v1.json` + tích hợp cycle (chạy sau vòng strategy, 1 short/symbol khi chưa mở lệnh) — xong.
3. **Conditional Hedge Engine** — module `core/hedge/` (hedge_rules, hedge_decision_engine, hedge_sizer, hedge_config) + `config/hedge_strategy.v1.json` — xong.
4. **Decision layer** — trong `review_positions_and_act`: tính PnL/risk, load hedge config, gọi `hedge_allowed_for_position`; khi allowed ghi action `HEDGE_PARTIAL` (chưa thực thi mở lệnh hedge) — xong.

## 4. Chấp nhận (Acceptance)

- Short: không short ngay vì pump; short chỉ khi có confirmation; có scoring + filter; có partial TP/BE/trailing/proactive (dùng chung với proactive_exit hiện có).
- Hedge: không hedge vô điều kiện; chỉ khi in profit hoặc MTF rõ; ratio giới hạn; có unwind plan; log/journal theo dõi được.
