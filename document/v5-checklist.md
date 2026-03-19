# So sánh v4 vs v5 và việc cần làm cho v5

## Thông điệp chính v5

- **v4 không đảm bảo có lợi nhuận** — v4 giúp: không trade ngu lặp lại, biết sai ở đâu, cải tiến liên tục. Không = profit.
- **3 thứ quyết định lời/lỗ:** Edge, Risk Management, Execution Discipline.
- **Công thức:** Edge × Risk × Feedback Loop = Profit.
- **Lộ trình v5:** 1 strategy → 50–100 trades → reflect + optimize → thêm strategy 2 → scale vốn.

---

## So sánh từng phần

### 1. EDGE (lợi thế thực sự)

| v5 yêu cầu | Hiện tại (v4) | Việc cần làm |
|------------|----------------|--------------|
| 2–3 strategy có **edge thật** (pattern xác suất >50%, RR đủ, lặp lại được) | 4 strategy: trend_following, breakout_momentum, mean_reversion, liquidity_sweep_reversal — gần MA/RSI/momentum, chưa chứng minh edge | **Đo lường edge:** thống kê winrate, RR, drawdown theo từng strategy (50–100 lệnh). Chọn 1 edge duy nhất chạy trước (v5 Phase 2). Cân nhắc thêm/đổi strategy theo pattern v5 (liquidation cascade, fake breakout, funding extreme, trend sau squeeze). |
| Không nhiều strategy, nhưng rõ ràng | Đang có 4 strategy cùng chạy | **Mode “1 strategy”:** config/flag để chỉ bật 1 strategy, chạy 50–100 lệnh rồi mới mở thêm. |

### 2. RISK MANAGEMENT (“cực chặt”)

| v5 yêu cầu | Hiện tại (v4) | Việc cần làm |
|------------|----------------|--------------|
| max risk/trade 0.5–1% | `default_risk_pct = 0.01` (1%) ✅ | Giữ 0.5–1%; có thể thêm config `max_risk_pct_per_trade` (cap cứng). |
| max daily loss | `max_daily_loss_pct` ✅ | Đã có. Có thể bổ sung **kill switch** theo R (xem dưới). |
| **max consecutive loss stop** | Chưa có | **Thêm:** sau N lệnh thua liên tiếp → không mở lệnh mới (cooldown hoặc dừng đến ngày sau). Cần đếm consecutive loss từ journal/trades. |
| **Position sizing theo volatility** | Position size = risk_dollars / stop_distance (theo SL) | **Tùy chọn v5:** position size theo ATR/volatility (đã có ATR trong sl_tp_update) — risk engine nhận ATR hoặc volatility, giới hạn size theo biến động. |
| Không all-in | Size bị giới hạn bởi cash và risk_dollars ✅ | Đã đảm bảo. |
| **Kill switch** (vd -3R/ngày → dừng trade) | Chưa có | **Thêm:** ngưỡng daily loss theo **R** (số lần R thua trong ngày, vd -3R) → từ chối mở lệnh mới. Cần tổng R từ các lệnh đóng trong ngày. |

### 3. EXECUTION DISCIPLINE

| v5 yêu cầu | Hiện tại (v4) | Việc cần làm |
|------------|----------------|--------------|
| Không lệch DB vs Binance | Sync từ Binance, merge position ✅ | Tiếp tục kiểm tra reconcile; có thể thêm health check định kỳ. |
| Không miss SL | TP/SL trên sàn (Binance) hoặc check_sl_tp_and_close ✅ | Đã có. |
| Không duplicate order | Logic 1 position/symbol (hoặc max_per_symbol), dedupe ✅ | Đã có. |
| Không overtrade | max_concurrent_trades, max_daily_loss ✅ | **“Không overtrade” rõ hơn:** có thể thêm max_trades_per_day, cooldown sau khi đóng lệnh. |
| Không FOMO khi spike | Chưa có guard rõ | **Tùy chọn:** filter tín hiệu khi giá biến động đột biến (spike) — vd skip nếu |change_24h| > X% hoặc volume spike bất thường. |

### 4. JOURNAL + REFLECTION (đã đạt v4)

| v5 yêu cầu | Hiện tại | Việc cần làm |
|------------|----------|--------------|
| Journal chuẩn, có context, có reason | Journal v4: reasons, market_context, exit_reason, mistake_tags ✅ | Giữ nguyên, đảm bảo đủ cho “50–100 lệnh analyze”. |
| Reflection loop mỗi ngày (AI hoặc rule) | Reflection engine + suggested_actions + run_reflection ✅ | Có thể thêm báo cáo “theo strategy” (winrate, RR, drawdown) cho 1 strategy đang chạy. |

### 5. LỘ TRÌNH V5 (phase thực thi)

| Phase v5 | Nội dung | Việc cần làm |
|----------|----------|--------------|
| **Phase 1** | Fix journal, log full context | ✅ Đã xong (v4). |
| **Phase 2** | Chạy **1 strategy duy nhất**, 50–100 trades | **Config “single strategy mode”:** chỉ bật 1 strategy (active hoặc candidate). Script/report đếm số lệnh đã đóng theo strategy → đạt 50–100 rồi mới sang Phase 3. |
| **Phase 3** | Reflection + optimize | ✅ Đã có reflection + candidate + backtest. Có thể thêm báo cáo “sau 50–100 lệnh” (winrate, RR, drawdown theo strategy). |
| **Phase 4** | Thêm strategy thứ 2 | Bật thêm 1 strategy trong config, tiếp tục log + reflect. |
| **Phase 5** | Scale vốn | Quyết định vốn/risk khi đã ổn định; có thể chỉ cần config/settings. |

### 6. DẤU HIỆU “CHƯA READY” (v5) — Cần trả lời được

| Câu hỏi v5 | Cách đạt | Việc cần làm |
|------------|----------|--------------|
| Strategy nào win? | Thống kê theo strategy từ journal/trades | **Dashboard hoặc report:** winrate, RR, drawdown **theo từng strategy** (đã có strategy_accuracy, có thể bổ sung RR, drawdown, số lệnh). |
| Regime nào lỗ? | Thống kê theo regime | **Thêm:** phân tích lệnh thua theo regime (từ journal.regime); hiển thị trên dashboard hoặc reflection. |
| Vì sao lệnh thua? | Journal exit_reason + mistake_tags ✅ | Đã có. |
| Thống kê 50–100 lệnh? | Đủ sample để đánh giá | **Report hoặc dashboard:** “Số lệnh đã đóng theo strategy” (và tổng); cảnh báo “chưa đủ 50 lệnh” cho strategy đang focus. |

---

## Danh sách việc cần làm (ưu tiên)

### Ưu tiên cao (risk + kill switch + 1 strategy) — ✅ ĐÃ LÀM

1. **Kill switch theo R:** Checkbox + ngưỡng R trên Dashboard (dưới "Lưu cấu hình đánh thật"). Lưu vào dashboard_overrides.json. Risk engine từ chối mở lệnh khi daily R ≤ -ngưỡng.
2. **Max consecutive loss stop:** Ngưỡng N (0 = tắt) trong Dashboard "Consecutive loss stop"; cycle đếm lệnh thua liên tiếp từ trades, risk engine từ chối khi count ≥ N.
3. **Single-strategy mode:** Selectbox "Chỉ 1 strategy" trên Dashboard; lưu vào overrides; cycle chỉ chạy strategy được chọn (hoặc tất cả nếu để trống). Kèm mục tiêu “50–100 trades” cho strategy đó.

### Ưu tiên trung bình (observability + roadmap) — ✅ ĐÃ LÀM

4. **Báo cáo “sau 50–100 lệnh”:** Expander "v5: Số lệnh theo strategy & regime" — số lệnh đã đóng theo strategy, gợi ý "cần N nữa" nếu < 50.
5. **Phân tích lỗ theo regime:** Cùng expander — số lệnh theo regime, số lỗ, winrate theo regime ("regime nào lỗ").
6. **Position sizing theo volatility (tùy chọn):** Risk engine nhận ATR hoặc volatility; giới hạn size theo biến động (vd max size = f(ATR)) để tránh size quá lớn khi vol cao.

### Ưu tiên thấp (tùy chọn)

7. **Chống FOMO spike:** Filter tín hiệu khi |change_24h| hoặc volume spike vượt ngưỡng (skip hoặc giảm size).
8. **Max trades per day / cooldown:** Giới hạn số lệnh/ngày; cooldown (phút) sau khi đóng lệnh trước khi cho mở lại.
9. **Edge thật:** Sau khi có 50–100 lệnh cho 1 strategy, đánh giá edge (winrate, RR, drawdown). Nếu không đạt → xem xét đổi/thiết kế lại strategy theo pattern v5 (liquidation, fake breakout, funding extreme, v.v.).

---

## Tóm tắt

- **v4** đã đáp ứng: journal đầy đủ, reflection, candidate, backtest, dashboard. **v5** nhấn mạnh: **profit** phụ thuộc **edge + risk chặt + execution**, không chỉ “thông minh”.
- **Chuẩn bị v5:** Làm chặt risk (kill switch -3R/ngày, consecutive loss stop), chế độ 1 strategy + mục tiêu 50–100 lệnh, báo cáo theo strategy/regime để biết “strategy nào win, regime nào lỗ”, rồi mới thêm strategy và scale.

File này dùng làm checklist; có thể chuyển từng mục thành task trong project hoặc script triển khai từng bước.
