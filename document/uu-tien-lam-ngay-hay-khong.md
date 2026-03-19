# Những việc có cần làm luôn không? (Rủi ro / Khuyến nghị)

Đánh giá từng mục: **làm ngay** vs **theo dõi rồi chỉnh** vs **làm sau**.

---

## Đã xong — không cần làm thêm

| Việc | Trạng thái |
|------|------------|
| **DB cũ cần thêm cột tp_sl_explanation** | ✅ Đã có: migration script + `ensure_journal_tp_sl_explanation_column()` khi chạy dashboard/worker. |

---

## Không cần làm luôn — nên theo dõi trước

| Việc | Lý do |
|------|--------|
| **Ngưỡng mặc định (atr_block_pct, regime_scores, max_portfolio_heat_r…)** | Cần **số liệu thực tế** (bao nhiêu lệnh bị chặn, size bị cắt, heat thực tế) mới chỉnh được. Chạy vài ngày, xem log/rejected_signals và dashboard profit layer rồi mới tinh chỉnh. Làm ngay dễ chỉnh sai. |
| **Chạy vài ngày, xem log volatility guard và size thực tế** | Đây là **bước bắt buộc** trước khi chỉnh ngưỡng; không phải “làm code” ngay mà là **vận hành + quan sát**. |

---

## Có thể làm sớm (nếu muốn cải thiện rõ)

| Việc | Làm ngay? | Gợi ý |
|------|-----------|--------|
| **override_risk_pct chỉ đọc từ active, chưa merge candidate** | Tùy chọn | Nếu bạn hay dùng profit.candidate và muốn “effective config = active + candidate override” khi chạy (không cần promote mới áp dụng) thì có thể thêm bước merge trong cycle khi đọc `base_risk_pct`. Code nhỏ, rủi ro thấp. |
| **Allocation “same strategy” giảm size mạnh** | Tùy chọn | Chỉ làm khi thấy **thực tế** size bị giảm quá nhiều (ví dụ luôn 0.75x khi đã có 1 lệnh cùng strategy). Có thể thêm config `same_strategy_reduce` = 0.9 thay vì 0.75, hoặc chỉ áp dụng khi open_positions > N. |

---

## Trung hạn — không cần làm “luôn”

| Việc | Lý do |
|------|--------|
| **Proactive exit / profit protection (casecheck)** | Module lớn (proactive_exit_engine, reversal score, profit_protection_mode). Làm theo `proactive-exit-engine-tasks.md` khi bạn sẵn sàng ưu tiên tính năng này; không bắt buộc ngay để hệ thống chạy ổn. |
| **TP nhiều tầng (TP1/TP2) + trailing trong app** | Thiết kế và tích hợp execution (partial close, trailing logic). Làm sau khi có proactive_exit_engine hoặc khi audit TP cho thấy cần gấp. |

---

## Dài hạn — làm khi có thời gian

| Việc | Lý do |
|------|--------|
| **Metric “xác suất chạm TP theo strategy”** | Cải thiện phân tích và dashboard; không ảnh hưởng logic mở/đóng lệnh. Làm khi muốn dashboard “giàu” hơn. |
| **Lưu “last TP/SL update reason” khi cập nhật SL/TP** | Tiện cho audit và học từ lệnh; không block vận hành. Có thể thêm khi đã ổn định profit layer và proactive exit. |

---

## Tóm tắt: Có cần làm luôn không?

- **Không** — Phần lớn không cần làm ngay:
  - Ngưỡng mặc định: theo dõi vài ngày rồi chỉnh.
  - Proactive exit, TP1/TP2, trailing: trung hạn.
  - Xác suất chạm TP, last TP/SL reason: dài hạn.
- **Đã xong:** Cột `tp_sl_explanation` (DB + auto-ensure).
- **Tùy chọn sớm** (nếu muốn):
  - Merge profit.candidate vào effective config cho `base_risk_pct`.
  - Nới allocation same-strategy (config hoặc điều kiện) **sau khi** thấy size bị giảm mạnh trong thực tế.

Ưu tiên hiện tại: **chạy ổn định, xem log và số liệu**, rồi mới chỉnh ngưỡng và quyết định làm proactive exit / TP nhiều tầng khi nào.
