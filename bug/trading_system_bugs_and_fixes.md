# Trading System – Bug & Issue Analysis (For Cursor Fix)

## 1. Tổng quan

Dựa trên log runtime + dashboard metrics, hệ thống hiện tại:

- hoạt động ổn định về mặt execution (Binance TP/SL OK)
- risk engine đã có filter tốt hơn
- không overtrade

Tuy nhiên:

- **edge âm (profit factor < 1)**
- **win rate thấp (~33%)**
- **nhiều lệnh thua rất nhanh sau khi vào**

=> Vấn đề không nằm ở infra, mà nằm ở **entry quality + exit logic + strategy alignment**

---

## 2. Critical Issues (Ưu tiên sửa ngay)

## 2.1. No Follow-Through Exit Missing (thiếu thoát sớm khi lệnh không chạy)

### Hiện tượng

- nhiều log:
  - `sl hit in under 5 min` (76 lần)
  - `loss after short hold` (117 lần)

- lệnh vào xong:
  - không đi đúng hướng
  - nhưng vẫn giữ cho đến khi hit SL

### Nguyên nhân

- chỉ có hard stop (SL / max_hold_minutes)
- **không có soft exit khi momentum fail**

### Hậu quả

- lỗ tích tụ nhanh
- giảm win rate
- giảm expectancy

### Fix đề xuất

Implement **Fast Exit Guard**:

```python
if position.capital_bucket == "fast":
    if holding_time_minutes >= 10:
        if unrealized_pnl_pct < 0 and mfe_pct < 0.002:
            close_position(reason="no_follow_through")
```

Hoặc theo nến:

```python
if bars_since_entry >= 3:
    if price_not_moving_in_favor:
        exit()
```

---

## 2.2. Strategy Mismatch với Fast Capital

### Hiện tượng

- fast bucket đang dùng:
  - `trend_following`
  - `breakout_momentum`

- nhưng behavior thực tế:
  - vào lệnh kiểu swing
  - giữ không đủ nhanh

### Nguyên nhân

- `trend_following` không phù hợp cho fast scalp
- thiếu strategy riêng cho fast

### Hậu quả

- entry trễ
- SL bị hit nhanh
- không đạt mục tiêu "win fast"

### Fix đề xuất

Tách strategy riêng:

```json
"fast_strategy_names": [
  "breakout_momentum",
  "liquidity_sweep_reversal"
]
```

Giảm hoặc remove `trend_following` khỏi fast bucket.

---

## 2.3. Over-Extended Candle Entry vẫn generate signal

### Hiện tượng

- log liên tục:
  - `Last 1h candle over-extended`
  - `Price chasing candle high`

- nhưng vẫn tạo nhiều `SIGNAL_CANDIDATE`

### Nguyên nhân

- filter nằm ở risk layer (muộn)
- strategy vẫn generate signal trước

### Hậu quả

- noise nhiều
- tốn compute
- log rác

### Fix đề xuất

Đưa filter lên **strategy level**:

```python
if is_overextended_candle:
    return None
```

---

## 2.4. Position Size Too Small Spam

### Hiện tượng

- SAHARA bị reject liên tục:
  - `final_size_usd ~ 11.5`

### Nguyên nhân

- sizing tính xong mới reject
- không có pre-check

### Hậu quả

- spam log
- waste CPU cycle

### Fix đề xuất

Thêm pre-filter:

```python
if expected_position_size < min_notional_threshold:
    skip_signal_early
```

---

## 2.5. Liquidity Sweep Reversal chưa được validate edge

### Hiện tượng

- system mở lệnh:
  - `liquidity_sweep_reversal`

- nhưng:
  - không có thống kê riêng
  - chưa biết win rate

### Nguyên nhân

- chưa có performance tracking theo strategy

### Hậu quả

- có thể đang dùng strategy không có edge

### Fix đề xuất

Thêm metrics:

```json
{
  "strategy": "liquidity_sweep_reversal",
  "win_rate": ...,
  "avg_pnl": ...,
  "mfe": ...,
  "mae": ...
}
```

---

## 3. Medium Issues

## 3.1. Strategy Overlap (multi-signal conflict)

### Hiện tượng

- mỗi symbol có nhiều strategy cùng lúc:
  - trend_following
  - breakout_momentum
  - reversal

### Hậu quả

- decision complexity cao
- risk layer phải lọc quá nhiều

### Fix đề xuất

Thêm **strategy priority**:

```python
if regime == "high_momentum":
    prefer breakout_momentum
    disable mean_reversion
```

---

## 3.2. Fast Mode chưa đủ "nhanh"

### Hiện tượng

- lệnh fast vẫn giữ 30–90 phút
- không exit sớm khi fail

### Fix

- giảm:
  - `max_hold_minutes_fast = 60`
- thêm:
  - early exit logic (section 2.1)

---

## 3.3. Correlation Guard chưa implement

### Hiện tượng

- config có:
  - `correlation_guard_max_same_sector_fast`

- nhưng chưa dùng

### Fix

Implement:

```python
if count_same_sector_positions >= limit:
    reject_new_signal
```

---

## 4. Low Priority Issues

## 4.1. Logging noise cao

- nhiều SIGNAL_CANDIDATE nhưng bị reject sau

Fix:
- giảm log level
- hoặc filter sớm hơn

---

## 4.2. Dashboard vs Worker mismatch

### Hiện tượng

- Dashboard hiển thị nhiều signal
- Worker reject phần lớn

### Fix

- hiển thị thêm:
  - "pre-risk filtered signals"

---

## 5. Root Cause Summary

### Core problem không phải infra mà là:

1. Entry chưa đủ tốt
2. Exit chưa đủ nhanh
3. Strategy chưa align với regime + capital bucket
4. Thiếu learning loop theo strategy performance

---

## 6. Priority Fix Order (cho Cursor)

### Phase 6 (bắt buộc)

1. Fast Exit Guard (no-follow-through exit)
2. Remove trend_following khỏi fast
3. Strategy-level overextended filter

### Phase 7

4. Strategy performance tracking
5. Correlation guard
6. Strategy priority system

### Phase 8

7. Smart sizing pre-check
8. Dashboard alignment

---

## 7. Expected Outcome After Fix

Sau khi fix:

- win rate: tăng từ ~33% → 45–55%
- profit factor: > 1.1
- giảm mạnh:
  - sl hit < 5 min
  - loss after short hold

---

## 8. Kết luận

Hệ thống hiện tại đã:

- chạy ổn định
- có risk control tốt

Nhưng chưa đạt profitability do:

- thiếu exit thông minh
- strategy chưa phù hợp fast capital

=> Sau khi implement các fix trên, hệ thống sẽ chuyển từ:

"safe but losing"

→

"controlled + profitable"

