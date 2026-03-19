# Kiểm tra casecheck — Profit protection & Proactive exit

## Kết luận: **Chưa xử lý logic**

Nội dung `document/casecheck` mô tả module **profit protection + proactive exit** (chế độ bảo vệ lãi, thoát chủ động khi có đảo chiều xác nhận). Phần lớn yêu cầu **chưa được triển khai** trong codebase.

---

## Đối chiếu từng yêu cầu

| Yêu cầu casecheck | Trạng thái | Ghi chú |
|-------------------|------------|--------|
| **Module `proactive_exit_engine.py`** | ❌ Chưa có | Không tồn tại file này. |
| **profit_protection_mode** (kích hoạt khi >= 1.5R hoặc >= 40% ROI) | ❌ Chưa có | Không có khái niệm "mode" hay ngưỡng theo R / % ROI. |
| **Trong profit_protection_mode: (1) Move SL to lock profit** | ⚠️ Một phần | Có lock profit trong `sl_tp_update._suggest_lock_profit_sl` nhưng theo **lock_profit_min_usd** (USD cố định), không theo 1.5R hay 40% ROI. |
| **(2) Optional partial take profit** | ❌ Chưa có | Không có logic đóng một phần vị thế (partial TP). |
| **(3) Monitor for confirmed reversal (not weak pullback)** | ❌ Chưa có | Không có exit score, không phân biệt pullback vs confirmed reversal. |
| **Confirmed reversal (exit score)** — close below EMA, break swing low, bearish engulfing, volume spike, LH+LL, momentum weakening | ❌ Chưa có | Không có module tính điểm đảo chiều từ các tín hiệu này. |
| **Config:** profit_protection_activation_r, partial_take_profit_pct, trailing_sl_mode, proactive_exit_threshold, reversal signals weights | ❌ Chưa có | Các key này không xuất hiện trong config (settings / json). |
| **Log reasons:** moved_sl_to_profit, partial_tp_taken, proactive_exit_triggered, reversal_exit_score | ❌ Chưa có | Không có log/action với đúng các reason này. |
| **Chỉ proactive exit khi đã trong profit_protection_mode** | ❌ Chưa có | Không có flow “chỉ thoát chủ động khi đã bật profit protection”. |
| **Return explanation object for dashboard** | ❌ Chưa có | Không có object giải thích cho dashboard cho flow proactive exit. |

---

## Đã có trong code (liên quan nhưng không đủ)

- **Lock profit (USD):** `core/reflection/sl_tp_update.py` — `_suggest_lock_profit_sl` + `lock_profit_min_usd`, `lock_profit_buffer_pct` trong config. Kéo SL lên khi lãi chưa chốt >= min_profit_usd (theo USD), **không** theo R hay % ROI và **không** gắn với “profit protection mode”.
- **Trailing stop Binance:** `binance_use_trailing_stop`, `binance_trailing_callback_pct` — trailing trên sàn, **không** phải “trailing_sl_mode” hay logic reversal trong casecheck.
- **Proactive close hiện tại:** `proactive_close_if_risk_off`, `max_hold_hours` trong cycle — đóng theo regime / thời gian giữ, **không** theo reversal score hay profit protection mode.

---

## Việc cần làm để “xử lý logic” casecheck

1. **Thêm module** `proactive_exit_engine.py` (vd. trong `core/` hoặc `core/profit/`).
2. **Định nghĩa profit_protection_mode:** kích hoạt khi unrealized profit >= `profit_protection_activation_r` (R) **hoặc** >= ngưỡng % ROI (vd. 40%).
3. **Trong profit_protection_mode:**
   - Gọi/ tích hợp logic move SL to lock profit (có thể tái dùng/ mở rộng từ `_suggest_lock_profit_sl` nhưng theo R/ROI và mode).
   - (Tùy chọn) Partial take profit theo config `partial_take_profit_pct`.
   - Chỉ khi đã trong mode này mới tính **reversal exit score** và cho phép proactive exit.
4. **Reversal / exit score:** implement các tín hiệu: close below short EMA/MA, break recent swing low, bearish engulfing, volume spike on bearish candle, lower high + lower low, momentum weakening; tổng hợp thành score, so sánh với `proactive_exit_threshold` và config weights.
5. **Config:** thêm (vd. trong `profit.active.json` hoặc settings): `profit_protection_activation_r`, `partial_take_profit_pct`, `trailing_sl_mode`, `proactive_exit_threshold`, `reversal_signals_weights`.
6. **Log & dashboard:** log mỗi hành động với reason: `moved_sl_to_profit`, `partial_tp_taken`, `proactive_exit_triggered`, `reversal_exit_score`; trả về explanation object để dashboard hiển thị.
7. **Tích hợp vào cycle/review:** gọi proactive exit engine sau khi đã xác định position có TP/SL và (nếu dùng mode) đã vào profit_protection_mode; không đóng trên “weak pullback”, chỉ khi score vượt ngưỡng (confirmed reversal).

Khi làm xong các bước trên thì có thể coi logic casecheck đã được xử lý đầy đủ.
