# Audit: Dự án đã trả lời được các vấn đề trong document/check chưa?

Đối chiếu với từng mục trong `document/check` và bảng recheck (A–E).

---

## 1. Có học từ dữ liệu thật không — **ĐÃ CÓ**

| Yêu cầu | Trạng thái | Bằng chứng (code) |
|--------|------------|--------------------|
| Vì sao vào lệnh | ✅ | `JournalEntry.reasons` (JSON), `context_builder.build_entry_context()` |
| Market regime lúc vào | ✅ | `market_context` (price, change_24h, volume_24h), `JournalEntry.regime` |
| Confidence | ✅ | `StrategySignal.confidence`, lưu vào Position + journal (setup_score / entry_reason) |
| Risk score | ✅ | `JournalEntry.risk_score`, truyền từ cycle khi tạo journal |
| Exit reason | ✅ | `JournalEntry.exit_reason` (tp_hit, sl_hit, sync_binance, proactive, manual), suy từ `Trade.note` |
| Kết quả cuối cùng | ✅ | `JournalEntry.result_summary`, `add_outcome()` với PnL, result_r |
| Mistake tags / failure pattern | ✅ | `JournalEntry.mistake_tags` (sl_very_fast, loss_short_hold, …), `repeated_mistakes` trong reflection |

**Kết luận:** Journal đầy đủ theo v4; hệ thống có thể học từ dữ liệu thật.

---

## 2. Có reflection loop thật không — **ĐÃ CÓ**

| Yêu cầu | Trạng thái | Bằng chứng |
|--------|------------|------------|
| Job chạy định kỳ | ✅ | Worker: `run_cycle_job`, `system_review_job` (10 phút), reflection qua dashboard / script |
| Strategy nào đang lỗ | ✅ | `learn_from_history` (win rate theo strategy+symbol+side), `strategy_accuracy`, warnings |
| Regime nào không nên trade | ✅ | `disabled_under_regime` trong candidate, proactive_close_if_risk_off (đóng long khi risk_off) |
| Lỗi lặp lại là gì | ✅ | `repeated_mistakes` từ journal, `from_journal_mistakes` trong learned |
| Config nào nên giảm risk / tắt / sửa threshold | ✅ | `suggested_actions` (AI + rule), `apply_suggested_actions_to_candidate`: disable_strategy, disable_strategy_under_regime |
| Candidate config | ✅ | `strategy.candidate.json`, Optimizer Agent chỉ ghi candidate |
| Disable strategy under regime | ✅ | `optimizer_agent` apply type `disable_strategy_under_regime` |
| Increase min confidence / reduce risk per trade | ⚠️ | Có thể nằm trong suggested_actions (AI); chưa có type cụ thể trong optimizer_agent (chỉ disable / regime) |

**Kết luận:** Reflection loop thật; có candidate và disable under regime. “Increase min confidence” / “reduce risk” chưa có action type rõ trong optimizer.

---

## 3. Có validation trước khi tự sửa không — **ĐÃ CÓ**

| Yêu cầu | Trạng thái | Bằng chứng |
|--------|------------|------------|
| Config active | ✅ | `config/strategy.active.json` |
| Config candidate | ✅ | `config/strategy.candidate.json` |
| Backtest / replay compare | ✅ | `core/backtest/engine.py`, `core/validate/compare_configs.py` (klines → metrics) |
| Promotion rules | ✅ | `core/validate/promotion_rules.py`: PF improvement, max drawdown increase, min trades |
| AI không sửa active luôn | ✅ | Optimizer chỉ ghi candidate; promote qua script/backtest riêng |

**Kết luận:** Có validation; promote chỉ khi candidate vượt active theo rules.

---

## 4. Có self-healing về execution không — **CÓ PHẦN LỚN**

| Yêu cầu | Trạng thái | Bằng chứng |
|--------|------------|------------|
| DB khác Binance | ✅ | `sync_positions_from_binance`, cập nhật `portfolio.cash_usd = available balance` mỗi cycle |
| TP/SL attach lỗi | ✅ | `get_current_sl_tp_from_binance`, `update_position_sl_tp`, kiểm tra -2021 (trigger ngay) trước khi đặt |
| Partial fill | ✅ | Binance: dùng `avgPrice`, `executedQty` để ghi Position |
| Duplicate order | ✅ | `max_positions_per_symbol`, bỏ qua khi đã có vị thế cùng symbol; chưa có idempotency key theo order |
| Worker chết giữa chừng / reconnect sau restart | ✅ | Mỗi cycle gọi `sync_positions_from_binance` + `check_sl_tp_and_close` → trạng thái khôi phục theo sàn |
| Kill switch khi drawdown vượt ngưỡng | ✅ | Kill switch R/ngày (dashboard), `max_daily_loss_pct`, `max_consecutive_loss_stop` |

**Kết luận:** Self-healing execution đủ cho vận hành; duplicate order mới ở mức “không mở thêm vị thế trùng”, chưa có idempotency key.

---

## 5. Sáu khối “đủ thông minh” — **ĐỦ**

| Khối | Trạng thái |
|------|------------|
| Full trade journal | ✅ |
| Reflection engine | ✅ |
| Candidate config generation | ✅ |
| Backtest/validation before promotion | ✅ |
| Execution reconciliation với Binance | ✅ |
| Risk kill-switch + strategy health guard | ✅ (kill switch, consecutive loss, daily loss; strategy_accuracy, learned_from_history) |

---

## 6. Bảng recheck đúng chuẩn (A–E)

### A. Self-learning

| Câu hỏi | Pass? |
|---------|-------|
| Có lưu full trade context không | ✅ |
| Có AI reflection theo ngày không | ✅ |
| Có sinh candidate config không | ✅ |
| Có so sánh candidate vs active không | ✅ |
| Có promotion rules không | ✅ |

### B. Strategy intelligence

| Câu hỏi | Pass? |
|---------|-------|
| Có nhận diện regime không | ✅ |
| Có strategy health score không | ✅ (strategy_accuracy, learned warnings) |
| Có tự tắt strategy đang fail không | ✅ (qua candidate: disable_strategy, disable_under_regime) |
| Có confidence score thật không hay chỉ nhãn | ✅ (số thật 0.55–0.72 từ strategy, dùng trong risk/size) |

### C. Risk intelligence

| Câu hỏi | Pass? |
|---------|-------|
| Có max daily loss không | ✅ |
| Có cooldown sau chuỗi thua không | ✅ (max_consecutive_loss_stop) |
| Có max exposure theo symbol không | ✅ (max_positions_per_symbol, max_concurrent_trades) |
| Có volatility guard không | ⚠️ (regime risk_off; chưa có guard riêng kiểu ATR) |
| Có block trade reason log không | ✅ (rejected_signals_log, Blocked Trades trên dashboard) |

### D. Execution reliability

| Câu hỏi | Pass? |
|---------|-------|
| Có sync/reconcile với Binance không | ✅ |
| Có xử lý partial fill không | ✅ |
| Có kiểm tra TP/SL thực sự tồn tại trên sàn không | ✅ |
| Có recovery sau restart không | ✅ (sync mỗi cycle) |

### E. Observability

| Câu hỏi | Pass? |
|---------|-------|
| Dashboard: vì sao vào lệnh | ✅ (Post-Trade Review, reasons) |
| Dashboard: vì sao bị chặn lệnh | ✅ (Blocked Trades) |
| Dashboard: strategy health | ✅ |
| Dashboard: reflection summary | ✅ |
| Dashboard: candidate config status | ✅ |

---

## 7. “Đủ tốt để tin” — trả lời được không cần người đoán?

| Câu hỏi | Trả lời được? |
|---------|----------------|
| Hôm nay thua vì strategy nào? | ✅ (strategy_accuracy, learned_from_history, journal theo strategy) |
| Regime nào nên dừng trade? | ✅ (risk_off, disabled_under_regime, proactive_close) |
| Nếu sửa config A thì backtest có tốt hơn config hiện tại không? | ✅ (compare_configs, promotion_rules) |
| Lệnh bị chặn vì risk hay vì tín hiệu yếu? | ✅ (rejected_signals với reason: daily loss, kill switch, consecutive loss, …) |
| Worker restart ngay bây giờ, hệ thống có khôi phục trạng thái đầy đủ không? | ✅ (sync từ Binance mỗi cycle, DB cập nhật theo sàn) |

---

## Kết luận ngắn

- **Đa số** các vấn đề trong `document/check` và bảng recheck (A–E) **đã được trả lời** bởi dự án hiện tại.
- **Còn thiếu / yếu:**
  - **Volatility guard** rõ ràng (ngoài regime risk_off).
  - **Suggested action** dạng “increase min confidence” / “reduce risk per trade” chưa có type tương ứng trong optimizer_agent (chỉ mới disable strategy / regime).
- Theo chuẩn trong `document/check`, **v5 có thể xem là đủ 6 khối** (full journal, reflection, candidate, backtest/promotion, reconciliation, kill-switch + strategy health). Phần lớn bảng recheck **pass**; chỉ một vài ô (volatility guard, và action “increase confidence”/“reduce risk”) còn có thể bổ sung sau.
