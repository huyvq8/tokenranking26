# Đánh giá những thay đổi của bản hiện tại

Tài liệu này đánh giá tổng thể các thay đổi đã được triển khai trong dự án (profit layer v6, audit TP, casecheck, journal TP/SL explanation).

---

## 1. Tổng quan thay đổi

### 1.1 Profit layer (v6) — đã triển khai

| Thành phần | File / config | Trạng thái |
|------------|----------------|------------|
| **Phase 1: Volatility guard** | `core/profit/volatility_guard.py`, `config/profit.active.json`, cycle | ✅ Có: block/reduce theo ATR và \|change_24h\| |
| **Phase 2: Dynamic sizing** | `core/profit/position_sizer.py`, sizing trong profit.active | ✅ Có: confidence_mult × regime_score × strategy_weight × portfolio_heat_mult |
| **Phase 3: Strategy weight + Expectancy + Allocation** | `strategy_weight_engine.py`, `expectancy_engine.py`, `allocation_engine.py` | ✅ Có: weight theo PF/win rate, expectancy map (strategy×regime×side), allocation mult |
| **Phase 4: Optimizer actions** | `core/ai/optimizer_agent.py`, profit.candidate | ✅ Có: reduce_risk_per_trade, reduce_weight_under_regime, increase_sl_atr_multiplier, decrease_tp_rr |
| **Phase 5: Dashboard profit** | `apps/dashboard/app.py` | ✅ Có: 5 panel (Profit Layer Decision, Strategy Allocation, Volatility Guard, Portfolio Heat, Expectancy Map) |
| **Risk engine** | `core/risk/engine.py` | ✅ Có: override_risk_pct từ profit config |

### 1.2 Audit TP & Journal

| Thay đổi | Mô tả |
|----------|--------|
| **Audit TP SIRENUSDT** | `document/audit-tp-sirenusdt-long.md`: cách tính TP, RR, so với ATR/kháng cự/lịch sử, verdict “quá lạc quan”, đề xuất TP1/TP2 + trailing + proactive exit. |
| **TP/SL explanation** | `JournalEntry.tp_sl_explanation`, `build_tp_sl_explanation(signal)`, cột “TP/SL lý do” trên dashboard Post-Trade Review. |

### 1.3 Tài liệu & chưa triển khai

| Nội dung | Trạng thái |
|----------|------------|
| **Casecheck (profit protection + proactive exit)** | ❌ Chưa code: `document/casecheck-result.md` + `document/proactive-exit-engine-tasks.md` mô tả việc cần làm; module `proactive_exit_engine.py` chưa có. |
| **So sánh v6 & ưu tiên** | `document/v6-so-sanh-va-uu-tien.md` |
| **Trả lời TP/SL/RR/xác suất** | `document/answers-tp-sl-rr-resistance-probability.md` |

---

## 2. Điểm mạnh của bản hiện tại

- **Kiến trúc rõ:** Profit layer tách khỏi risk, config `profit.active.json` thống nhất (volatility_guard, sizing, allocation, strategy_weight), dễ bật/tắt từng phần.
- **An toàn hơn:** Volatility guard chặn hoặc giảm size khi ATR/|change_24h| cao; không phá flow cũ (risk → execution).
- **Sizing có ý nghĩa:** Size phụ thuộc confidence, regime, strategy weight, portfolio heat; không còn “một size cho mọi tín hiệu”.
- **Optimizer linh hoạt:** Có thể giảm risk %, giảm weight theo regime, tăng SL ATR, giảm TP RR qua candidate; reflection → suggested_actions → candidate.
- **Dashboard hỗ trợ ra quyết định:** Có số liệu profit layer (công thức, allocation, strategy weight, expectancy map) và lý do TP/SL trong journal.
- **Tài liệu đồng bộ:** So sánh v6, audit TP, casecheck, proactive exit tasks giúp biết “đã làm gì” và “còn thiếu gì”.

---

## 3. Rủi ro & khoảng trống

### 3.1 Cấu hình & vận hành

- **Ngưỡng mặc định:** atr_block_pct, atr_reduce_pct, regime_scores, max_portfolio_heat_r đang là giá trị mẫu; cần theo dõi thực tế (số lệnh bị chặn, size bị cắt) để chỉnh.
- **Strategy weight khi ít dữ liệu:** min_sample = 5, lookback 30 ngày; với strategy mới hoặc ít trade, weight = 1.0 → không sai nhưng chưa “học” được.
- **Expectancy map:** Phụ thuộc Journal có regime; nếu nhiều lệnh cũ không có journal/regime thì nhóm “unknown” lớn, chất lượng expectancy thấp.

### 3.2 Logic & edge cases

- **Allocation “same strategy”:** Đang giảm mult khi đã có ≥1 lệnh cùng strategy; với max_positions_per_symbol = 1 và nhiều symbol, có thể giảm size hơi mạnh so với ý “heat” (cần xem lại có cần tách “same symbol” vs “same strategy”).
- **override_risk_pct:** Chỉ đọc từ profit.active (sizing.base_risk_pct); profit.candidate chưa được merge vào “effective” config khi chạy (chỉ khi promote candidate → active).
- **TP/SL explanation:** Chỉ lưu lúc mở lệnh; khi review_positions_and_act cập nhật SL/TP thì lý do cập nhật nằm trong note của Trade/executor, không ghi ngược vào journal tp_sl_explanation (nên chấp nhận hoặc bổ sung “last update reason” sau).

### 3.3 Chưa làm

- **Proactive exit / profit protection (casecheck):** Chưa có `proactive_exit_engine.py`, chưa profit_protection_mode, chưa reversal score, chưa partial TP → vẫn thiếu so với casecheck.
- **TP nhiều tầng (TP1/TP2) + trailing nội bộ:** Audit đề xuất TP1/TP2 + trailing; hiện chỉ có Binance trailing (callback %) và TP cố định, chưa có TP1/TP2 hay trailing “trong app” cho từng lệnh.
- **Cơ sở dữ liệu:** Cột `journal_entries.tp_sl_explanation` mới; DB cũ cần migration (ALTER TABLE) nếu không tạo DB mới.

---

## 4. Khuyến nghị

### 4.1 Ngắn hạn (vận hành)

- Chạy vài ngày với profit layer bật, xem log rejected_signals (volatility_guard) và size thực tế (sau dynamic sizing); chỉnh atr_block_pct / atr_reduce_pct / regime_scores nếu chặn quá nhiều hoặc quá ít.
- Nếu dùng profit.candidate: có quy trình promote (backtest + promotion script) và ghi rõ “effective config = active, candidate chỉ khi promote”.

### 4.2 Trung hạn (tính năng)

- **Proactive exit (casecheck):** Làm theo `document/proactive-exit-engine-tasks.md` (proactive_exit_engine.py, profit_protection_mode, reversal score, log reason_code) và tích hợp vào review_positions_and_act.
- **TP nhiều tầng / trailing:** Thiết kế TP1/TP2 (vd. % từ entry hoặc R) và trailing “trong app” (hoặc rõ ràng dùng Binance trailing cho runner); có thể gắn với proactive exit (sau TP1 chuyển trailing + proactive exit khi reversal).

### 4.3 Dài hạn (chất lượng)

- Bổ sung metric “xác suất chạm TP theo strategy” (tp_hit_count / total per strategy) và hiển thị trên dashboard.
- Cân nhắc lưu “last TP/SL update reason” vào journal hoặc bảng phụ khi update_position_sl_tp được gọi từ review.

---

## 5. Kết luận

- **Bản hiện tại** đã thực hiện đầy đủ **profit layer v6** (Phase 1–5), **audit TP** cho vị thế mẫu, **giải thích TP/SL trong journal** và dashboard, cùng **tài liệu** so sánh v6, casecheck và proactive exit.
- **Điểm mạnh:** Kiến trúc profit layer rõ, an toàn hơn (volatility guard), sizing có ý nghĩa, optimizer và dashboard hỗ trợ tốt.
- **Rủi ro/khoảng trống:** Cấu hình mặc định cần theo dõi, allocation/override_risk cần làm rõ cách dùng, thiếu proactive exit và TP nhiều tầng/trailing theo casecheck/audit.
- **Ưu tiên tiếp theo:** (1) Vận hành và tinh chỉnh profit config, (2) Triển khai proactive_exit_engine theo casecheck, (3) Thiết kế TP1/TP2 + trailing và gắn với proactive exit.
