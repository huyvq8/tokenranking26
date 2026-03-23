# System v10 — Đặc tả config

**File runtime:** `config/system_v10.v1.json`  
**Template đầy đủ:** `config/system_v10.v1.example.json`

---

## 1. Cờ gốc

| Key | Kiểu | Mặc định | Ý nghĩa |
|-----|------|----------|---------|
| `version` | int | `1` | Schema version |
| `enabled` | bool | **`false`** | **Tắt = toàn bộ hành vi v10 tùy chọn không kích hoạt** (code path v9) |

### 1c. `phase3_opportunity_ranking` (Phase 3)

| Key | Kiểu | Mặc định | Mô tả |
|-----|------|----------|--------|
| `enabled` | bool | **false** | Bật ranking advisory ghi vào `system_v10_scan_snapshot` (`version` 3) |
| `weights` | object | xem `core/system_v10/config.py` | Trọng số 5 thành phần (tự normalize) |
| `top_n_all_strategy` | int | 30 | Giới hạn danh sách `all_strategy_top` |
| `top_n_execution_scope` | int | 20 | Giới hạn `execution_scope_top` |
| `missed_min_final_score` | float | 0.45 | Ngưỡng `final` tối thiểu cho `missed_due_to_execution_scope` |
| `top_n_missed` | int | 15 | Giới hạn missed |
| `advisory_portfolio_fit_default` | float | 0.75 | Portfolio fit không đọc DB trong universe refresh |

### 1e. `phase35_ranking_validation` (Phase 3.5)

| Key | Kiểu | Mặc định | Mô tả |
|-----|------|----------|--------|
| `enabled` | bool | **false** | Hiển thị block Ranking validation trên Dashboard (Market Scanner) |
| `windows_hours` | int[] | `[24, 168]` | Cửa sổ tính giờ (168 = 7 ngày) |
| `top_reject_codes_n` | int | 12 | Số mục cho top reject stage / reason |
| `top_blocked_list_n` | int | 15 | Giới hạn bảng “Top-ranked but blocked” |

Chi tiết matching: `docs/v10/system_v10_phase35_ranking_validation.md`.

### 1f. `phase4a_advisory_router` (Phase 4a)

| Key | Kiểu | Mặc định | Mô tả |
|-----|------|----------|--------|
| `enabled` | bool | **false** | Sau mỗi cycle: emit `advisory_decision` + ghi file last |
| `why_not_chosen_peer_n` | int | 8 | Số peer kế tiếp trong cùng list ranked để giải thích |
| `reason_tags_limit` | int | 12 | Giới hạn `reason_tags` trên chosen |
| `ranking_validation_windows_hours` | int[] | `[24]` | Cửa sổ gọi `build_ranking_validation_report` (embed excerpt) |
| `include_ranking_validation` | bool | true | Tắt để bỏ đọc JSONL nặng mỗi cycle |
| `top_reject_codes_n` / `top_blocked_list_n` | int | 8 / 10 | Truyền vào ranking validation khi embed |
| `persist_last_path` | string | `storage/system_v10_advisory_last.json` | File JSON advisory mới nhất |

Doc: `docs/v10/system_v10_phase4a_advisory_router.md`.

### 1g. `phase4b_advisory_outcome_comparison` (Phase 4b)

| Key | Kiểu | Mặc định | Mô tả |
|-----|------|----------|--------|
| `enabled` | bool | **false** | Dashboard + gọi `build_advisory_outcome_comparison_report` |
| `horizons_minutes` | int[] | `[15, 60, 240]` | Map sang nhãn `15m` / `1h` / `4h` (bỏ qua phút khác) |
| `tie_epsilon_pct` | float | 0.00015 | Ngưỡng coi là tie khi so return proxy |
| `max_advisory_events` | int | 200 | Giới hạn số event advisory gần nhất |
| `klines_limit` | int | 120 | `limit` mỗi lần fetch klines |
| `max_missed_outperform_samples` | int | 50 | Số dòng tối đa trong output missed outperform |

Doc: `docs/v10/system_v10_phase4b_advisory_outcome_comparison.md`.

### 1d. `execution` (cờ tương lai)

| Key | Kiểu | Mặc định | Mô tả |
|-----|------|----------|--------|
| `apply_opportunity_ranking` | bool | **false** | Khi true (chưa triển khai): cycle có thể dùng ranking — **Phase 3 không bật hành vi này** |

### 1b. `observability` (Phase 1)

| Key | Kiểu | Mặc định (trong code merge) | Ý nghĩa |
|-----|------|-----------------------------|---------|
| `emit_gate_taxonomy_in_logs` | bool | `true` (khi `enabled: true`) | Ghi `v10_*` vào payload `entry_rejected` + sample cycle summary |

Khi `enabled: false`, các field này **không** được emit dù sub-key là gì.

---

## 2. `scanner`

| Key | Kiểu | Mặc định | Mô tả |
|-----|------|----------|--------|
| `persist_scan_snapshot_path` | string | `data/system_v10_scan_snapshot.json` | Đường dẫn tương đối project root |
| `phase2_all_strategy_market_view` | bool | `true` (merge code) | Khi `enabled` + `single_mode`: chấm cả 4 strategy cho snapshot market; **không** đổi merge execution |
| `use_wide_symbol_universe` | bool | false | (Tương lai) scan symbol rộng hơn pre_rank |
| `max_scan_symbols_soft_cap` | int \| null | null | Trần mềm số symbol trong một pass scan |

**Schema gợi ý snapshot (Phase 2):**

```json
{
  "version": 1,
  "updated_at_unix": 0,
  "symbols_scanned": [],
  "by_strategy": {},
  "aggregate_rank": []
}
```

---

## 3. `execution`

| Key | Kiểu | Mô tả |
|-----|------|--------|
| `inherit_from_universe_v9_execution_symbols` | bool | true = giữ hành vi hiện tại (`execution_symbols`) |
| `max_concurrent_evaluate_per_cycle` | int \| null | Giới hạn symbol evaluate mỗi cycle (null = không giới) |

---

## 4. `opportunity_ranking`

| Key | Kiểu | Mô tả |
|-----|------|--------|
| `enabled` | bool | Bật layer xếp hạng đa strategy |
| `strategies_in_rank` | string[] | Danh sách tên strategy tham gia rank |
| `weights` | object | Trọng số optional theo strategy |
| `top_n_per_strategy` | int | Số dòng top mỗi strategy đưa vào bảng tổng hợp |
| `cross_strategy_aggregate` | string | `max_score` \| `weighted` \| (mở rộng sau) |

---

## 5. `risk_tradability`

| Key | Kiểu | Mô tả |
|-----|------|--------|
| `enabled` | bool | Bật pipeline reject/floor theo v10 |
| `executable_floor_usd_source` | string | Tham chiếu nguồn floor (vd. `profit.active.json:sizing.internal_min_trade_usd`) — implement đọc resolved profit config |
| `forbid_silent_below_floor` | bool | true: không được coi nhẹ size dưới floor; phải reject có stage |
| `require_explicit_reject_stage` | bool | true: mọi reject sau scan ngắn phải có `blocking_stage` |
| `reject_reason_must_include_stage` | bool | true: reason payload phải có field stage cho observability |

**Các giá trị `blocking_stage` đề xuất:** `SETUP_VALIDITY`, `EXECUTION_SAFETY`, `PORTFOLIO_INTELLIGENCE`, `SIZING`.

---

## 6. `gates.groups`

Ánh xạ **logical gate** → nhóm (chỉ dùng khi `gates.taxonomy_enabled` true):

- **setup_validity** — điều kiện setup / signal.  
- **execution_safety** — thị trường, sàn, bot-edge, anti-freeze.  
- **portfolio_intelligence** — heat, allocation, exploration, consecutive loss.

Danh sách chuỗi trong mỗi nhóm là **gợi ý**; code Phase 3 có thể dùng registry (`gate_code` → group).

---

## 7. `portfolio_allocation`

| Key | Kiểu | Mô tả |
|-----|------|--------|
| `enabled` | bool | Bật slot / quota v10 (có thể map sang exploration_quota hiện có) |
| `core_slots_max` | int \| null | Trần slot core |
| `exploration_slots_max` | int \| null | Trần slot exploration (hoặc delegate `anti_freeze.exploration_quota`) |
| `per_strategy_max_open` | object | `strategy_name` → int |

---

## 8. `learning`

| Key | Kiểu | Mặc định khuyến nghị | Mô tả |
|-----|------|----------------------|--------|
| `advisory_only` | bool | **true** | Chỉ báo cáo / proposal |
| `auto_apply_tuning` | bool | **false** | Cấm auto-apply mọi tuning v10 |
| `gate_tuning_phase3_auto_apply` | bool | false | Khóa cứng auto-apply Phase 3 |

---

## 9. Merge semantics

`core/system_v10/config.py` merge shallow trên key cấp 1; nested dict merge đệ quy. Key không có trong file JSON giữ default nội bộ (Phase 1: chỉ `version` + `enabled`).

---

## 10. Không tự đổi config giao dịch

- `profit.active.json`, `universe.active.json`, `strategy_runtime_governance.v1.json`, `dashboard_overrides.json` **không** bị ghi bởi loader v10.  
- Chỉ operator chỉnh tay hoặc tooling có xác nhận.
