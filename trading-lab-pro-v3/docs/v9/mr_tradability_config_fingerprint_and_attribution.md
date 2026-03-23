# MR tradability: config fingerprint và compressor attribution

Mục tiêu: khi so sánh báo cáo **trước / sau** chỉnh config, cần biết log thuộc **regime** nào và reject/clamp đến từ **stage** nào trong chuỗi sizing.

## Config fingerprint

- **Nguồn:** `core/observability/mr_tradability_config_fingerprint.py` — `build_mr_tradability_config_fingerprint` / `build_mr_tradability_config_fingerprint_for_report`.
- **Trong vòng lặp bot:** sau `compute_bot_edge_decision`, `core/orchestration/cycle.py` gắn fingerprint vào context; `core/observability/decision_log.py` chèn `mr_tradability_config_fingerprint` vào payload **`entry_opened`** và **`entry_rejected`** (khi context có giá trị).
- **Trong report/dashboard:** `build_mr_tradability_validation_report` thêm khóa top-level **`config_fingerprint`** — snapshot **tại thời điểm chạy report** (DB + config đọc lại), không phải hash của từng dòng log cũ.

Các trường chính (schema v1):

| Trường | Ý nghĩa |
|--------|---------|
| `bot_edge_selected_mode` | Mode bot edge đang chọn (tương đương “bot edge mode” hiệu lực). |
| `risk_multiplier_applied` | Hệ số risk đã áp dụng từ quyết định bot edge. |
| `defensive_risk_multiplier_config` | `DEFENSIVE.risk_multiplier` trong config phẳng (nếu có). |
| `single_strategy_mode` | Single-strategy mode hiệu lực. |
| `tradable_floor_clamp_enabled` | `sizing.tradable_floor_clamp_when_viable.enabled` (clamp khi pre-brain size còn “viable”). |
| `mr_adaptive_target_cooldown_seconds` | Target cooldown adaptive MR (từ adaptive re-entry config). |
| `strict_min_signal_score_mean_reversion` | Ngưỡng strict min signal score cho mean reversion. |
| `fingerprint_hash` | SHA-256 16 ký tự đầu của JSON canonical các trường trên (ổn định để group regime). |

**Lưu ý:** log cũ có thể mang `fingerprint_hash` khác với `config_fingerprint` trên báo cáo hiện tại — đó là điều mong đợi khi đổi config; dùng hash **trên từng event** để group lịch sử, dùng **report fingerprint** để ghi nhận “đang chạy cấu hình gì” khi xem dashboard/CLI.

## Compressor attribution (trong validation report)

`build_mr_tradability_validation_report` thêm per-window **`compressor_attribution`**:

- **`by_primary_compressor_stage`**: đếm từ `entry_rejected` — `sizing_trace.sizing_reject_classification.primary_compressor_stage` (fallback: `payload.primary_compressor_stage` nếu có).
- **`by_first_stage_below_tradable`**: đếm từ `sizing_trace.post_sizing_modifier_chain.first_stage_below_tradable`.
- **`entry_opened_with_clamp_by_fingerprint_hash`**: số lần mở lệnh có `tradable_floor_clamp_applied`, group theo `mr_tradability_config_fingerprint.fingerprint_hash` trên payload (nếu thiếu → `unknown`).
- **`top_primary_compressor_stages`**, **`top_first_stage_below_tradable`**, **`top_clamp_fingerprint_hashes`**: bảng rút gọn cho CLI/dashboard.

## CLI và dashboard

- **CLI:** `python scripts/report_mr_tradability_validation.py` — in block config fingerprint và top stages mỗi window (24h / 7d mặc định). `--json` trả full object (gồm `config_fingerprint` và `compressor_attribution`).
- **Dashboard:** section MR tradability — expander fingerprint + hai cột 24h/7d cho top stages.

## Không tự động sửa config

Fingerprint và attribution chỉ **quan sát / báo cáo**. Không có auto-write vào file config từ luồng này.

## File liên quan

- `core/observability/mr_tradability_validation.py` — report + aggregation.
- `core/observability/mr_decision_log_context.py` — context fingerprint trong cycle.
- `core/observability/decision_log.py` — gắn fingerprint vào `entry_opened` / `entry_rejected`.
- `scripts/report_mr_tradability_validation.py` — CLI.
