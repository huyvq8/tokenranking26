# MR tradability — chính sách quyết định từ metrics (advisory)

Tài liệu mô tả **gợi ý** sinh ra từ `build_mr_tradability_validation_report` → `recommendation` / `overall_recommendation`. **Không có auto-write config**; mọi thay đổi `bot_edge_modes`, `profit.active`, `adaptive_reentry` đều chỉnh tay sau khi operator đọc lý do.

## Quy trình vận hành đề xuất

1. Chạy paper **24–72h** với config hiện tại; **chưa nới thêm** cho đến khi cohort clamp và MR adaptive có mẫu thật.
2. Xem **CLI** `scripts/report_mr_tradability_validation.py` hoặc **Dashboard** (MR tradability validation).
3. Ra quyết định theo số liệu:
   - **Pass tiền đề:** `clamp_usage_rate` thấp–vừa phải, `opened_count` tăng, `fast_stopout_rate` cohort clamp **không** xấu đi rõ so với normal.
   - **Clamp quá cao:** multiplier nền (DEFENSIVE) vẫn chặt → ưu tiên **tăng nhẹ `DEFENSIVE.risk_multiplier`** khi fast stop **không** xấu hơn normal đáng kể.
   - **Fast stop clamp xấu hơn normal rõ:** **siết clamp eligibility** (hoặc tạm tắt clamp + thu mẫu), **không** tăng risk multiplier để che triệu chứng.
4. **Nới config chỉ khi có evidence.** Thứ tự ưu tiên: (1) nhẹ `DEFENSIVE.risk_multiplier` → (2) cân nhắc nới MR adaptive cooldown → **không** hạ `min_signal_score` trong giai đoạn này.

## Trạng thái tổng hợp (`overall_recommendation.status`)

| Status | Ý nghĩa (advisory) |
|--------|---------------------|
| **healthy** | Không có cảnh báo nặng; có thể chỉ cần tiếp tục giám sát. |
| **watch** | Thiếu mẫu, hoặc tín hiệu lẫn lộn — chờ thêm paper / đủ `n_closed`. |
| **warning** | Fast stopout cohort clamp cao hơn normal đáng kể (guardrail) — ưu tiên siết clamp. |

`source_window`: cửa sổ (ưu tiên **7d** rồi **24h**) dùng để chọn status “xấu nhất”.

## Rule engine (tóm tắt kỹ thuật)

Ngưỡng mặc định trong `DEFAULT_RECOMMENDATION_THRESHOLDS` (`core/observability/mr_tradability_validation.py`), có thể override qua tham số `recommendation_thresholds` khi gọi report (API nội bộ).

1. **`opened_count` < `min_opened_for_reco` (5)** → `watch`, không đề xuất move.
2. **Guardrail `CLAMP_COHORT_FAST_STOPOUT_ELEVATED`** → `warning`, đề xuất `tighten_tradable_floor_clamp_eligibility`; **gỡ** mọi đề xuất tăng DEFENSIVE mult và nới MR cooldown.
3. **`clamp_usage_rate` > `clamp_usage_rate_suggest_defensive_mult` (30%)**, không có (2), đủ `n_closed` normal & clamp (≥8), và `fast_stopout_rate_clamp ≤ 1.25 × normal` → `watch` (nếu đang healthy), đề xuất `consider_slight_increase_defensive_risk_multiplier`.
4. **Guardrail `CLAMP_USAGE_RATE_HIGH` (35%)** mà chưa có đề xuất (3) → thêm lý do “multiplier nền có thể chặt”.
5. **Cohort MR adaptive** có `n_closed ≥ 5`: nếu `win_rate` không thấp hơn normal quá `mr_win_rate_vs_normal_max_gap` (12%) → đề xuất `keep_or_slightly_relax_mr_adaptive_cooldown`; ngược lại → giữ cooldown, thu mẫu.

## Output fields

Mỗi cửa sổ (`windows["24h"]` / `["7d"]`):

- `recommendation.status` — `healthy` | `watch` | `warning`
- `recommendation.reasons` — danh sách chuỗi giải thích
- `recommendation.suggested_next_config_moves` — `{ action, detail, config_touch[] }`
- `recommendation.advisory_only` — luôn `true`

Top-level:

- `overall_recommendation` — gộp theo rule “worst window wins”
- `recommendation_thresholds` — snapshot ngưỡng đã dùng

## Liên quan

- Metrics & cohort: `docs/v9/validation_after_mr_tradability_fix.md`
- Code: `build_window_recommendation`, `summarize_overall_validation_status` trong `core/observability/mr_tradability_validation.py`
