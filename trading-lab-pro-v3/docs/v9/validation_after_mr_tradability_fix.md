# Validation sau MR tradability fix (clamp + adaptive re-entry)

## Mục đích

Theo dõi 24h / 7d sau khi bật **tradable floor clamp** và **MR adaptive short cooldown**: cohort, tỷ lệ dùng clamp, reject dưới ngưỡng tradable (trước/sau bước clamp trong log), và cảnh báo khi clamp dùng quá nhiều hoặc fast stopout cohort clamp cao hơn baseline.

## Nơi xem

| Kênh | Mô tả |
|------|--------|
| **Dashboard** | Streamlit → section **“MR tradability validation (clamp + adaptive cooldown)”** (dưới Re-entry analytics, trên MR filter). Hiển thị JSON 24h / 7d + guardrail warnings. |
| **CLI** | `python scripts/report_mr_tradability_validation.py` (text) hoặc `... --json` (full JSON). |
| **Log** | `data/decision_log.jsonl` — `entry_opened` có `tradable_floor_clamp_applied`, `tradable_floor_clamp_detail`, `mr_adaptive_short_cooldown` / `reentry_reason_code`. |

## Cohort (3 nhánh)

- **normal_opened**: không `tradable_floor_clamp_applied` và không MR adaptive short-cooldown (`mr_adaptive_short_cooldown` / `reentry_reason_code == REENTRY_MR_ADAPTIVE_SHORT_COOLDOWN`).
- **opened_with_tradable_floor_clamp**: mọi lệnh mở có clamp.
- **opened_with_mr_adaptive_short_cooldown**: mọi lệnh mở qua nhánh cooldown MR ngắn.

Hai cohort sau **có thể trùng** cùng một lệnh (đếm trong cả hai).

## Metrics mỗi cohort

- `n_opened_logged` — số dòng `entry_opened` trong cửa sổ.
- `n_closed` — có `open_trade_id` và tìm được lệnh **close** cùng `position_id` trong DB.
- `win_rate`, `avg_pnl_usd`, `avg_realized_r` — trên tập đã đóng.
- `fast_stopout_rate_15m` — đóng trong ≤ 15 phút, PnL âm và close/source hoặc note gợi ý SL/stop.
- `median_hold_seconds` — trên lệnh đã đóng.

## Counters (toàn strategy mean_reversion trong cửa sổ)

- `opened_count`
- `clamp_usage_count`, `clamp_usage_rate` (= clamp / opened)
- `reentry_short_cooldown_count`
- `below_tradable_after_under_risk_count` — `entry_rejected` có `post_sizing_modifier_chain.after_under_risk_usd < effective_min_trade_usd`
- `below_tradable_after_clamp_count` — `after_tradable_clamp_usd < effective_min_trade_usd` (tức vẫn dưới min sau bước clamp)

Log cũ không có `post_sizing_modifier_chain` sẽ không vào hai counter reject (0).

## Guardrails (mặc định trong code)

| Code | Điều kiện |
|------|-----------|
| `CLAMP_USAGE_RATE_HIGH` | `clamp_usage_rate > 0.35` |
| `CLAMP_COHORT_FAST_STOPOUT_ELEVATED` | Cả normal và clamp có ≥ 8 lệnh đóng; `fast_stopout_rate_15m(clamp) ≥ 1.45 × normal` |

Ghi đè (sau này có thể thêm config file): truyền `guardrail_thresholds` vào `build_mr_tradability_validation_report` từ dashboard/CLI nếu mở rộng.

## Before / after (metrics)

- **Before:** không có field clamp / `post_sizing_modifier_chain` trên log cũ → `clamp_usage_count = 0`, reject counters = 0; cohort chủ yếu **normal_opened** (mọi open đều “normal” theo định nghĩa mới).
- **After:** khi Worker deploy mới, so sánh hai lần chạy CLI cách nhau 24h–7d, hoặc lưu snapshot `--json` định kỳ.
- Nếu còn file backup `decision_log.jsonl.bak`:  
  `python scripts/report_mr_tradability_validation.py --log data/decision_log.jsonl.bak --json > before.json`  
  rồi so với log hiện tại.

## Liên quan code

- `core/observability/mr_tradability_validation.py` — logic report.
- `core/orchestration/cycle.py` — gắn cờ lên `entry_opened`.
- `scripts/report_mr_tradability_validation.py` — CLI.

## Advisory decision policy

Gợi ý bước tiếp theo (healthy / watch / warning, suggested config moves) từ cùng report: xem **`docs/v9/mr_tradability_decision_policy.md`**. Không auto-ghi config.
