# Phân tích: Xu hướng long rõ nhưng lợi nhuận rất ít (vd. SIRENUSDT)

## 1. Tính toán lợi nhuận (từ ảnh)

- **Entry:** 0.85840 USDT  
- **Mark price:** 0.85882 USDT  
- **Size (notional):** 133.11710 USDT  
- **Margin:** 6.65 USDT (Cross 20x)  
- **Số lượng hợp đồng:** Size / Entry ≈ 133.12 / 0.8584 ≈ **155.08**  

**PnL (USDT):**  
`(Mark - Entry) × Số lượng = (0.85882 - 0.85840) × 155.08 ≈ 0.065 ≈ +0.06 USDT`

**ROI:**  
`PnL / Margin = 0.06 / 6.65 ≈ 0.9%` (khớp +0.98% trên app)

→ Công thức và số liệu khớp; lợi nhuận ít vì **giá gần như không đổi** so với entry (chỉ +0.05% từ 0.85840 lên 0.85882).

---

## 2. Nguyên nhân lợi nhuận ít

### a) **Vào lệnh muộn trong trend (chủ yếu)**

- Trên chart 1h: giá tăng mạnh từ khoảng **0.64274** lên đỉnh **0.88774** rồi pullback.
- **Entry 0.85840** nằm **gần đỉnh** (chỉ còn ~3,4% từ entry lên 0.88774), tức phần lớn trend đã đi xong.
- Hệ thống vào long khi:
  - **Trend Following:** `regime == "high_momentum"` và **change_24h > 3**.
  - **Breakout Momentum:** **change_24h > 6** và volume > 10M.
- Tức vào khi **momentum 24h đã thể hiện rõ** → thường là **sau** khi đã tăng mạnh → **vào muộn**, nên biên độ còn lại cho lệnh rất nhỏ.

### b) **Quy mô position nhỏ**

- Margin 6.65 USDT → position nhỏ → dù ROI ~1% thì **PnL tuyệt đối** vẫn rất thấp (+0.06 USDT).
- Size phụ thuộc risk (default_risk_pct, available_cash) và số vị thế; không phải lỗi tính toán mà là hệ quả của rule risk hiện tại.

### c) **Tóm tắt**

| Yếu tố | Ảnh hưởng |
|--------|-----------|
| **Entry gần đỉnh** | Phần lớn biên độ trend đã đi → còn rất ít room để tăng thêm → PnL thấp. |
| **Điều kiện vào dựa trên change_24h** | Vào khi momentum đã rõ → thường vào nửa sau/đỉnh trend. |
| **Position size nhỏ** | Làm PnL tuyệt đối nhỏ dù % có thể chấp nhận được. |

---

## 3. Hệ thống có tự hiểu và biết nên sửa gì không?

- **Reflection + suggested_actions:** Đã có (AI daily review + learn_from_history).  
- **Thiếu:** Chưa có metric/học rõ ràng cho **“đúng hướng nhưng lời rất ít”** (vào muộn).
- **Đã bổ sung:** Trong `learn_from_history`: nhận diện nhóm lệnh **thắng nhưng lời rất nhỏ** (vd. nhiều lệnh win với pnl < ngưỡng) → thêm cảnh báo **"win_but_small_profit"** và **suggested_action** kiểu **"improve_entry_timing"** (bật bộ lọc 4h, cân nhắc vào sớm hơn khi trend mới hình thành).

Chi tiết logic và cách dùng xem trong code: `core/reflection/learn_from_history.py` (warning mới) và `core/reflection/engine.py` (đưa vào suggested_actions).

---

## 4. Gợi ý hành động (người dùng + hệ thống)

- **Bật bộ lọc 4h:** `use_4h_trend_filter = true` → chỉ vào long khi nến 4h vẫn tăng (close ≥ open), giảm vào đúng lúc pullback/đỉnh.
- **Cân nhắc điều kiện vào sớm hơn:** Ví dụ cho phép long khi change_24h còn nhỏ hơn (vd. 1–3%) nhưng vẫn có volume/regime phù hợp (cần chỉnh strategy/config, thử paper trước).
- **Position size:** Nếu muốn PnL tuyệt đối lớn hơn với cùng ROI, cần tăng vốn/margin hoặc nới risk (trong giới hạn chấp nhận được).
