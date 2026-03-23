# System v10 — Phase 3.5: Ranking validation (trước execution)

**Mục tiêu:** đối chiếu các dòng trong `scanner.ranked_opportunities` (snapshot `data/system_v10_scan_snapshot.json`) với thực tế ghi trong `data/decision_log.jsonl` trong các cửa sổ thời gian (mặc định **24h** và **7d**).  
**Ràng buộc:** chỉ đọc log + snapshot — **không** đổi routing mở lệnh, không ghi snapshot mới từ module này.

---

## 1. Bật tính năng

Trong `config/system_v10.v1.json`:

```json
"phase35_ranking_validation": {
  "enabled": true,
  "windows_hours": [24, 168],
  "top_reject_codes_n": 12,
  "top_blocked_list_n": 15
}
```

- `enabled`: hiển thị block **Phase 3.5** trên Dashboard (tab System v10 → Market Scanner).  
- `windows_hours`: danh sách độ dài cửa sổ tính bằng **giờ** (`168` = 7 ngày). Nhãn hiển thị: `< 48` giờ → `{n}h`, `168` → `7d`, còn lại → `{n}h`.  
- `top_reject_codes_n`: số dòng tối đa cho `top_reject_stages` / `top_reject_reason_codes`.  
- `top_blocked_list_n`: số dòng tối đa cho bảng **Top-ranked but blocked**.

Cần có **Phase 3** (`phase3_opportunity_ranking.enabled`) để snapshot chứa `ranked_opportunities`.

---

## 2. Nhóm ranked (nguồn snapshot)

| Key | Ý nghĩa |
|-----|---------|
| `all_strategy_top` | Top-N toàn bộ market view (đa strategy). |
| `execution_scope_top` | Top trong các symbol thuộc `execution_symbols` tại thời điểm snapshot. |
| `missed_due_to_execution_scope` | Ứ viên điểm cao nhưng **không** nằm trong `execution_symbols`. |

Mỗi dòng ranked dùng khóa **`(symbol, strategy)`** với `symbol` upper-case, `strategy` như trong `STRATEGIES` (vd. `mean_reversion`).

---

## 3. Khớp với `decision_log`

### 3.1 `cycle_execution_summary`

Chỉ dùng `payload`:

- **`appeared_in_raw_candidates_count` (theo nhóm):** với mỗi dòng ranked `(S, T)`, đếm số **cycle** trong cửa sổ sao cho  
  `S ∈ evaluated_candidate_symbols` **và** `T ∈ strategy_scope_in_cycle`.  
  Chỉ số nhóm = **tổng** các đếm trên mọi dòng ranked trong nhóm (nhiều dòng / nhiều cycle → tổng có thể > số cycle).

- **`appeared_in_signals_fired_count`:** tương tự, thêm điều kiện `S ∈ signals_fired_symbols` và `T ∈ strategy_scope_in_cycle`.

**Hạn chế (proxy):** log cycle chỉ có `signals_fired_symbols` (danh symbol), không có cặp `(symbol, strategy)` từng tín hiệu. Khi một cycle có **nhiều** strategy trong `strategy_scope_in_cycle` và cùng một symbol có signal, **không** phân tách được strategy nào fire từ log — mọi strategy trong scope đều được tính là “có thể” khớp nếu symbol nằm trong `signals_fired_symbols`. Trường hợp **single-strategy scope** (thường gặp) thì khớp đáng tin cậy.

### 3.2 `entry_opened` / `entry_rejected`

Khớp chính xác theo cột top-level `symbol` + `strategy_name` với `(S, T)` ranked.

- **`appeared_in_entry_opened_count` / `appeared_in_entry_rejected_count` (theo nhóm):** tổng số dòng log (events) trong cửa sổ mà `(S, T)` thuộc **tập** các cặp của mọi dòng ranked trong nhóm.

- **`top_reject_stages`:** đếm `payload.v10_blocking_stage`, fallback `payload.blocking_stage`, không có thì `UNKNOWN`.

- **`top_reject_reason_codes`:** đếm `reason_code` (top-level hoặc trong `payload` nếu top-level rỗng).

Để có `v10_blocking_stage` đầy đủ, cần `observability.emit_gate_taxonomy_in_logs: true` (mặc định khi v10 bật).

---

## 4. Báo cáo JSON (`build_ranking_validation_report`)

Hàm: `core.system_v10.ranking_validation.build_ranking_validation_report`.

Cấu trúc rút gọn:

```json
{
  "ok": true,
  "generated_at_unix": 1700000000,
  "snapshot_written_at_unix": 1699999900,
  "windows_hours": [24, 168],
  "windows": {
    "24h": {
      "all_strategy_top": { "...": "..." },
      "execution_scope_top": { "...": "..." },
      "missed_due_to_execution_scope": { "...": "..." }
    },
    "7d": { }
  },
  "top_ranked_but_blocked": {
    "24h": [ { "... ranked row ...", "phase35_entry_opened_n": 0, "phase35_entry_rejected_n": 2 } ]
  },
  "missed_due_to_scope": {
    "24h": {
      "group_metrics": { },
      "sample_rows": [ { "symbol", "strategy", "final_opportunity_score", "strategy_score" } ]
    }
  },
  "comment_signals_proxy": "..."
}
```

Mỗi object nhóm trong `windows.*` gồm:

| Field | Kiểu | Mô tả |
|-------|------|--------|
| `ranked_keys_n` | int | Số dòng ranked hợp lệ `(symbol, strategy)` trong nhóm. |
| `appeared_in_raw_candidates_count` | int | Tổng (theo dòng × cycle) như mục 3.1. |
| `appeared_in_signals_fired_count` | int | Tổng proxy như mục 3.1. |
| `appeared_in_entry_opened_count` | int | Tổng events `entry_opened`. |
| `appeared_in_entry_rejected_count` | int | Tổng events `entry_rejected`. |
| `top_reject_stages` | `[{ "key", "count" }]` | Trong nhóm ranked, chỉ từ các reject khớp cặp. |
| `top_reject_reason_codes` | `[{ "key", "count" }]` | Tương tự. |

**Top-ranked but blocked:** lọc từ `execution_scope_top`: trong cửa sổ có `entry_rejected` ≥ 1 và `entry_opened` = 0 cho cùng `(S, T)`, sắp xếp theo `final_opportunity_score` giảm dần.

**Missed due to scope:** `group_metrics` = metrics của nhóm `missed_due_to_execution_scope`; `sample_rows` = tối đa 20 dòng đầu snapshot (chỉ một số cột, không đổi theo log).

---

## 5. Dashboard

Vị trí: **System v10 → Market Scanner**, sau bảng Phase 3 ranking, khi `phase35_ranking_validation.enabled` là `true`.

- **Ranking validation:** bảng metrics theo nhóm và theo từng cửa sổ.  
- **Top-ranked but blocked:** bảng từ `top_ranked_but_blocked`.  
- **Missed due to scope:** JSON metrics + bảng mẫu missed.

---

## 6. Tests

`tests/test_system_v10_phase35_ranking_validation.py` — snapshot + JSONL tạm; kiểm tra đếm raw/signals/open/reject và danh sách blocked.

---

## 7. Triển khai

| Thành phần | File |
|------------|------|
| Logic | `core/system_v10/ranking_validation.py` |
| Config mặc định | `core/system_v10/config.py` → `phase35_ranking_validation` |
| Dashboard | `apps/dashboard/app.py` |
| Ví dụ config | `config/system_v10.v1.example.json` |
