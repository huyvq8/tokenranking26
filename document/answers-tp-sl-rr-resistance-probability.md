# Trả lời 5 câu hỏi: TP, SL, RR, kháng cự, xác suất chạm TP

---

## 1. TP được tính từ công thức nào?

**TP (Take Profit) được đặt cố định theo từng strategy tại thời điểm phát tín hiệu**, không có công thức chung (không dùng ATR hay cấu trúc giá lúc vào lệnh).

**Công thức thực tế trong code** (`core/strategies/implementations.py`):

| Strategy | Side | Công thức TP |
|----------|------|---------------|
| trend_following | long | **TP = price × 1.06** (+6% so với giá vào lệnh) |
| breakout_momentum | long | **TP = price × 1.05** (+5%) |
| mean_reversion | long | **TP = price × 1.04** (+4%) |
| liquidity_sweep_reversal | short | **TP = price × 0.95** (−5%) |

- **Khi đã có lệnh:** TP có thể được **điều chỉnh sau** bởi `suggest_sl_tp_update` (rule-based hoặc AI), ví dụ khi có pattern `big_body_bull`: TP có thể được nới lên nhưng **bị giới hạn** bởi ATR (entry + 2.5×ATR), **đỉnh gần** (recent_high × 1.01) và `learned_max_tp_pct` từ lịch sử. Khi đó công thức thực tế là “TP đề xuất bị cap bởi min(cap_atr, cap_structure, cap_learned)” — xem `core/reflection/sl_tp_update.py` (rule_based_suggest, đoạn big_body_bull).
- **Trading style ngắn hạn:** Nếu `max_tp_pct_above_current > 0`, TP có thể bị giới hạn theo giá hiện tại: long thì TP ≤ current_price × (1 + pct), short thì TP ≥ current_price × (1 − pct).

**Tóm lại:** TP ban đầu = **entry × (1 ± X%)** với X% cố định theo strategy; sau đó có thể được cập nhật và giới hạn bởi ATR, cấu trúc đỉnh và học từ lịch sử.

---

## 2. SL được tính từ công thức nào?

**SL (Stop Loss) cũng được đặt cố định theo từng strategy tại thời điểm phát tín hiệu.**

**Công thức trong code** (`core/strategies/implementations.py`):

| Strategy | Side | Công thức SL |
|----------|------|---------------|
| trend_following | long | **SL = price × 0.97** (−3%) |
| breakout_momentum | long | **SL = price × 0.975** (−2.5%) |
| mean_reversion | long | **SL = price × 0.96** (−4%) |
| liquidity_sweep_reversal | short | **SL = price × 1.03** (+3%) |

- **Sau khi vào lệnh:** SL có thể được **cập nhật** bởi `suggest_sl_tp_update`: ví dụ lock profit (kéo SL lên khi lãi ≥ `lock_profit_min_usd`), hoặc rule-based (hammer/rejection_low → SL gần breakeven; engulfing_bear → SL dưới đáy nến). Các công thức này nằm trong `sl_tp_update.py` (lock profit và rule_based_suggest).

**Tóm lại:** SL ban đầu = **entry × (1 ∓ Y%)** với Y% cố định theo strategy; sau đó có thể được kéo lên/xuống theo lock profit và pattern nến.

---

## 3. RR hiện tại là bao nhiêu?

**RR (Risk:Reward)** được tính từ khoảng cách entry→SL (risk) và entry→TP (reward) **tại thời điểm strategy phát tín hiệu** (TP/SL cố định theo % như trên).

Công thức: **RR = |TP − entry| / |entry − SL|** (reward / risk theo khoảng cách giá).

| Strategy | Risk (|entry−SL|) | Reward (|TP−entry|) | **RR** |
|----------|--------------------------|----------------------------|--------|
| trend_following (long) | 3% | 6% | **2.0** |
| breakout_momentum (long) | 2.5% | 5% | **2.0** |
| mean_reversion (long) | 4% | 4% | **1.0** |
| liquidity_sweep_reversal (short) | 3% | 5% | **≈ 1.67** |

- RR có thể thay đổi **sau khi vào lệnh** nếu TP/SL được cập nhật bởi `suggest_sl_tp_update` (ví dụ nới TP, kéo SL), nhưng **RR “hiện tại” mặc định** khi mở lệnh là các giá trị trong bảng trên.
- Optimizer có thể ghi đè **max_tp_rr** theo strategy vào `strategy.candidate.json` (action `decrease_tp_rr`); khi nào candidate được áp dụng vào logic tính TP thì RR sẽ bị giới hạn theo giá trị đó (hiện tại logic strategy vẫn dùng % cố định, chưa đọc max_tp_rr khi tạo signal).

---

## 4. TP có vượt quá kháng cự gần nhất không?

**Khi mở lệnh:** TP **không** được so với kháng cự gần nhất. Strategy chỉ đặt TP theo % cố định (price × 1.06, 1.05, …), không có bước kiểm tra “resistance” hay “recent high” lúc vào lệnh.

**Sau khi có lệnh (khi gợi ý cập nhật TP):** Có kiểm tra **đỉnh gần** (proxy kháng cự):

- Trong `sl_tp_update.rule_based_suggest` (pattern `big_body_bull`): dùng `_recent_high(candles, 10)` — đỉnh cao nhất trong 10 nến gần nhất.
- **TP đề xuất không được vượt quá** `recent_high × 1.01` (đỉnh gần + 1%). Nếu candidate TP > cap này thì bị cắt xuống: **TP ≤ đỉnh gần × 1.01** — tức là **không vượt quá “kháng cự gần nhất”** (được xấp xỉ bằng recent high) khi **điều chỉnh TP sau**, chứ không phải lúc đặt TP ban đầu.

**Tóm lại:**  
- Lúc vào lệnh: TP **không** được kiểm tra với kháng cự; có thể vượt đỉnh gần.  
- Khi cập nhật TP (rule-based, big_body_bull): TP **bị giới hạn** bởi đỉnh gần (recent_high × 1.01), tức không vượt quá kháng cự gần nhất trong logic hiện có.

---

## 5. Xác suất chạm TP theo dữ liệu lịch sử của strategy này là bao nhiêu?

**Trong code hiện tại:**

- **Toàn portfolio:** Có thể suy ra tỷ lệ đóng lệnh do chạm TP qua `profit_by_exit_reason`:  
  **số lệnh đóng do TP** = `by_exit_reason["tp_hit"]["count"]`,  
  **tổng lệnh đóng** = `total_trades`.  
  → **Xác suất chạm TP (toàn bộ)** = `by_exit_reason["tp_hit"]["count"] / total_trades` (chỉ khi có dữ liệu đóng lệnh).

- **Theo từng strategy:** **Chưa có** metric “xác suất chạm TP theo strategy”.  
  - `compute_metrics` có **strategy_accuracy** với **win_rate** (tỷ lệ lệnh thắng) và số lệnh theo strategy, **không** tách riêng “đóng do tp_hit” theo strategy.  
  - `profit_by_exit_reason` không nhóm theo `strategy_name`, nên không có sẵn “xác suất chạm TP theo strategy này” trong code.

**Cách có được xác suất chạm TP theo strategy:**  
Cần thêm bước tính: với mỗi strategy, đếm số lệnh đóng có `exit_reason == "tp_hit"` (suy từ `Trade.note` hoặc journal) và chia cho tổng số lệnh đóng của strategy đó. Hiện tại **chưa có hàm hay dashboard nào tính và hiển thị con số này**; nếu cần, có thể thêm một metric (vd. trong `core/analytics/metrics.py`) kiểu `tp_hit_rate_by_strategy(db, portfolio_id, last_n_days)` trả về dict strategy → tỷ lệ chạm TP.

**Tóm lại:**  
- Xác suất chạm TP **toàn portfolio** có thể tính từ `profit_by_exit_reason` (tp_hit count / total).  
- Xác suất chạm TP **theo từng strategy** **chưa được tính trong code**; muốn có thì cần bổ sung metric/hàm mới.
