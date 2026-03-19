# Đề xuất việc cần làm cụ thể cho proactive_exit_engine.py

Tài liệu này liệt kê từng task cụ thể để triển khai module **profit protection + proactive exit** theo `document/casecheck`.

---

## 1. Tạo module và config

### 1.1 File mới: `core/profit/proactive_exit_engine.py`

- **Vị trí:** `trading-lab-pro-v3/core/profit/proactive_exit_engine.py` (cùng thư mục với volatility_guard, position_sizer).
- **Nội dung tối thiểu:**
  - Hàm `load_proactive_exit_config() -> dict`: đọc từ `config/profit.active.json` section `proactive_exit` (fallback default nếu không có).
  - Dataclass `ProactiveExitResult`:
    - `action: str` — `"HOLD"` | `"MOVE_SL"` | `"PARTIAL_TP"` | `"PROACTIVE_CLOSE"`
    - `reason: str` — lý do ngắn (để ghi note/log).
    - `reason_code: str` — một trong: `moved_sl_to_profit`, `partial_tp_taken`, `proactive_exit_triggered`, `reversal_exit_score`, hoặc rỗng nếu HOLD.
    - `in_profit_protection_mode: bool`
    - `reversal_exit_score: float | None` — điểm reversal (0–1 hoặc 0–100 tùy quy ước).
    - `explanation: dict` — object cho dashboard (xem mục 5).
  - Hàm chính: `evaluate_position(position, current_price, klines_1h, quote, config) -> ProactiveExitResult`.

### 1.2 Config: section `proactive_exit` trong `config/profit.active.json`

Thêm block (hoặc file riêng `config/proactive_exit.json` nếu muốn tách):

```json
{
  "proactive_exit": {
    "enabled": true,
    "profit_protection_activation_r": 1.5,
    "profit_protection_activation_roi_pct": 40.0,
    "partial_take_profit_pct": 0.0,
    "trailing_sl_mode": "lock_profit_r",
    "proactive_exit_threshold": 0.6,
    "reversal_signals_weights": {
      "close_below_ema": 0.25,
      "break_swing_low": 0.2,
      "bearish_engulfing": 0.2,
      "volume_spike_bearish": 0.15,
      "lower_high_lower_low": 0.1,
      "momentum_weakening": 0.1
    },
    "ema_period": 9,
    "swing_low_lookback": 5,
    "volume_spike_ratio": 2.0,
    "min_candles_for_score": 10
  }
}
```

- **Giải thích nhanh:**
  - `profit_protection_activation_r`: vào profit_protection_mode khi unrealized R >= giá trị này.
  - `profit_protection_activation_roi_pct`: vào mode khi ROI% >= giá trị này (OR với R).
  - `partial_take_profit_pct`: 0 = tắt; >0 = khi vào mode có thể chốt phần trăm vị thế (vd. 0.5 = 50%).
  - `trailing_sl_mode`: `"lock_profit_r"` = kéo SL để lock tối thiểu 1R lãi; có thể mở rộng sau (vd. `"breakeven"`, `"atr_trailing"`).
  - `proactive_exit_threshold`: chỉ đóng chủ động khi reversal_exit_score >= giá trị này (confirmed reversal).
  - `reversal_signals_weights`: trọng số từng tín hiệu, tổng nên = 1.0.

---

## 2. Logic profit_protection_mode và R/ROI

### 2.1 Tính unrealized R và ROI (trong engine)

- **Input:** `position` (entry_price, stop_loss, quantity, side), `current_price`.
- **risk_usd** = `|entry_price - stop_loss| * quantity` (nếu không có stop_loss thì không vào profit protection).
- **pnl_usd** = (current_price - entry_price) * quantity (long) hoặc (entry_price - current_price) * quantity (short).
- **unrealized_r** = pnl_usd / risk_usd (khi risk_usd > 0).
- **roi_pct** = (pnl_usd / (entry_price * quantity)) * 100.
- **in_profit_protection_mode** = (unrealized_r >= profit_protection_activation_r) HOẶC (roi_pct >= profit_protection_activation_roi_pct).

### 2.2 Hành vi khi chưa vào mode

- Trả về `action="HOLD"`, `reason_code=""`, `explanation` ghi rõ "Chưa đạt ngưỡng profit protection (cần >= X R hoặc Y% ROI)."
- Không gọi move SL theo profit protection, không partial TP, không tính proactive exit.

### 2.3 Hành vi khi đã vào mode

- **Bước 1 — Move SL to lock profit:**  
  Nếu `trailing_sl_mode == "lock_profit_r"`: gợi ý SL mới sao cho nếu chạm SL thì lãi tối thiểu ~1R (hoặc theo config). Có thể tái dùng ý tưởng từ `sl_tp_update._suggest_lock_profit_sl` nhưng tính theo R (vd. sl_lock = entry + 1R * (risk_per_unit) cho long). Trả về `action="MOVE_SL"`, `reason_code="moved_sl_to_profit"`, kèm giá trị SL đề xuất trong `explanation`.
- **Bước 2 — Partial TP (tùy chọn):**  
  Nếu `partial_take_profit_pct > 0`: trả về `action="PARTIAL_TP"`, `reason_code="partial_tp_taken"`, và tỷ lệ/quantity trong `explanation`. (Việc thực thi partial đóng do execution layer, xem mục 6.)
- **Bước 3 — Reversal score và proactive exit:**  
  Chỉ khi đã trong mode mới tính **reversal exit score**. Nếu score >= `proactive_exit_threshold` → `action="PROACTIVE_CLOSE"`, `reason_code="proactive_exit_triggered"`, đồng thời ghi `reversal_exit_score` và chi tiết tín hiệu trong `explanation`. Nếu score < ngưỡng → coi là pullback, không đóng (HOLD hoặc chỉ MOVE_SL/PARTIAL_TP nếu đã quyết ở bước 1–2).

---

## 3. Reversal exit score — các tín hiệu cụ thể

Tất cả tính từ `klines_1h` (và nếu có `quote` cho volume 24h). Cần ít nhất `min_candles_for_score` nến (vd. 10). Mỗi tín hiệu cho điểm 0 hoặc 1 (hoặc 0–1 theo mức độ), rồi nhân với weight và cộng tổng → **reversal_exit_score** (chuẩn hóa về 0–1).

- **close_below_ema (long):**  
  EMA(ema_period) của close; nến cuối close < EMA → 1, ngược lại 0. (Short: close_above_ema.)
- **break_swing_low (long):**  
  Swing low = min(low) trong `swing_low_lookback` nến trước nến cuối; nếu low nến cuối < swing low → 1. (Short: break swing high.)
- **bearish_engulfing (long):**  
  Dùng `core.patterns.candlestick.detect_patterns(klines)`; nếu `"engulfing_bear"` trong list → 1. (Short: engulfing_bull.)
- **volume_spike_bearish (long):**  
  Volume nến cuối / volume trung bình (vd. 5 nến trước) >= volume_spike_ratio và nến cuối bearish (close < open) → 1.
- **lower_high_lower_low (long):**  
  So sánh high/low 2–3 nến gần nhất: high giảm dần và low giảm dần → 1 (cấu trúc LH+LL).
- **momentum_weakening (long):**  
  Có thể dùng: (close - open) nến cuối nhỏ hơn nhiều so với (high - low), hoặc so sánh body% với nến trước (nến cuối body nhỏ hơn sau đợt mở rộng) → heuristic 0/1.

Mỗi tín hiệu sau khi nhân weight thì cộng lại, có thể chuẩn hóa: `score = min(1.0, sum(weight_i * signal_i) / sum(weights_used))` hoặc giữ tổng có trọng số rồi so sánh với `proactive_exit_threshold`.

---

## 4. Log và reason codes

- Mỗi khi engine trả về action khác HOLD:
  - Ghi log (logging module hoặc structured log) với: `reason_code`, `symbol`, `side`, `action`, `reversal_exit_score` (nếu có), và `explanation` (hoặc summary).
- Reason codes chuẩn: `moved_sl_to_profit`, `partial_tp_taken`, `proactive_exit_triggered`, `reversal_exit_score` (có thể dùng khi chỉ log score mà chưa đóng).
- Trong cycle/executor: khi gọi `update_position_sl_tp` hoặc `close_position` cho proactive exit, truyền `note=` chứa reason_code và mô tả ngắn (để lưu vào Trade/Journal).

---

## 5. Explanation object cho dashboard

Trả về trong `ProactiveExitResult.explanation` (dict), ví dụ:

```python
{
  "in_profit_protection_mode": True,
  "unrealized_r": 1.8,
  "roi_pct": 2.5,
  "action": "PROACTIVE_CLOSE",
  "reason_code": "proactive_exit_triggered",
  "reversal_exit_score": 0.72,
  "reversal_breakdown": {
    "close_below_ema": 1,
    "break_swing_low": 1,
    "bearish_engulfing": 1,
    "volume_spike_bearish": 0,
    "lower_high_lower_low": 1,
    "momentum_weakening": 0.5
  },
  "message": "Confirmed reversal (score 0.72 >= 0.6); proactive exit."
}
```

Dashboard có thể hiển thị bảng/block: symbol, side, action, reason_code, reversal_exit_score, reversal_breakdown, message.

---

## 6. Tích hợp vào cycle và execution

### 6.1 Điểm gọi engine

- Trong `SimulationCycle.review_positions_and_act`: sau khi đã có `quotes`, với mỗi `pos` có `stop_loss` và `take_profit` hợp lệ:
  - Lấy `klines_1h(pos.symbol, limit=20)` (hoặc 30 nếu cần swing).
  - Load config proactive_exit; nếu `enabled` thì gọi `evaluate_position(pos, current_price, klines, quote, config)`.
  - Nếu `result.action == "MOVE_SL"`: dùng SL đề xuất từ engine (và reason) gọi `executor.update_position_sl_tp(db, pos, new_sl, pos.take_profit, note=...)`; log `moved_sl_to_profit`.
  - Nếu `result.action == "PROACTIVE_CLOSE"`: gọi `executor.close_position(db, pos, current_price, note=...)` với note chứa reason_code và reversal_exit_score; log `proactive_exit_triggered`.
  - Nếu `result.action == "PARTIAL_TP"`: gọi method mới reduce_position (xem 6.2); log `partial_tp_taken`.
- Đảm bảo thứ tự: không proactive close nếu chưa vào profit_protection_mode (engine đã enforce trong logic).

### 6.2 Partial close (execution layer)

- Hiện tại `close_position` đóng toàn bộ. Cần thêm (nếu bật partial_take_profit_pct):
  - **Paper:** `simulator.reduce_position(db, position, reduce_quantity, exit_price, note)` — giảm `position.quantity`, ghi Trade với action `"partial_close"` (hoặc mở rộng schema), cập nhật portfolio.cash_usd tương ứng.
  - **Binance:** gửi order với `reduceOnly=True`, quantity = reduce_quantity; sau khi fill, cập nhật position trong DB (quantity còn lại) và ghi Trade tương tự.
- Engine chỉ trả về quyết định "partial TP X%"; cycle tính reduce_quantity từ position.quantity * partial_take_profit_pct và gọi reduce_position.

---

## 7. Checklist task cụ thể (theo thứ tự gợi ý)

| # | Task | File / vị trí |
|---|------|----------------|
| 1 | Thêm section `proactive_exit` vào `config/profit.active.json` (hoặc file riêng) với đủ key như mục 1.2. | `config/profit.active.json` |
| 2 | Tạo `ProactiveExitResult` và `load_proactive_exit_config()`. | `core/profit/proactive_exit_engine.py` |
| 3 | Implement hàm tính unrealized_r, roi_pct và `in_profit_protection_mode`. | `core/profit/proactive_exit_engine.py` |
| 4 | Implement move SL to lock profit (theo R) khi trong mode; trả về MOVE_SL + reason_code `moved_sl_to_profit`. | `core/profit/proactive_exit_engine.py` |
| 5 | Implement từng thành phần reversal score (close_below_ema, break_swing_low, bearish_engulfing, volume_spike_bearish, lower_high_lower_low, momentum_weakening) và tổng hợp score. | `core/profit/proactive_exit_engine.py` (có thể tách hàm `compute_reversal_exit_score`) |
| 6 | Implement `evaluate_position()`: tổng hợp mode → MOVE_SL / PARTIAL_TP / PROACTIVE_CLOSE / HOLD; điền `explanation` và `reason_code`. | `core/profit/proactive_exit_engine.py` |
| 7 | Trong `review_positions_and_act`: gọi engine; xử lý MOVE_SL và PROACTIVE_CLOSE (update SL hoặc close với note chứa reason_code). | `core/orchestration/cycle.py` |
| 8 | (Tùy chọn) Thêm `reduce_position` cho Paper + Binance; xử lý PARTIAL_TP trong cycle. | `core/execution/simulator.py`, `core/execution/binance_futures.py`, `cycle.py` |
| 9 | Log mỗi action với reason_code (moved_sl_to_profit, partial_tp_taken, proactive_exit_triggered, reversal_exit_score). | Trong cycle khi gọi executor hoặc trong engine trước return |
| 10 | Dashboard: thêm block hiển thị kết quả proactive exit (action, reason_code, reversal_exit_score, explanation) cho vị thế vừa được xử lý hoặc lịch sử. | `apps/dashboard/app.py` (vd. expander "Proactive Exit (profit protection)") |

Khi hoàn thành các task trên, logic casecheck cho proactive_exit_engine được xử lý đầy đủ và có thể mở rộng (thêm trailing mode, điều chỉnh weights) sau.
