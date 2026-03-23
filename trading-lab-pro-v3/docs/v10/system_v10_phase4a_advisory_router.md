# System v10 — Phase 4a: Advisory router (chỉ quan sát)

**Mục tiêu:** mỗi **cycle**, sau `cycle_execution_summary`, chọn một **advisory_best_candidate** từ `ranked_opportunities` trên scan snapshot, có thể kèm **excerpt** từ Phase 3.5 `ranking_validation`.  
**Ràng buộc:** không đổi routing / sizing / mở lệnh; chỉ `log_decision` + file last + dashboard.  
**Snapshot:** không ghi trực tiếp vào `system_v10_scan_snapshot.json` (tránh race với universe refresh); nguồn ranked vẫn đọc từ file snapshot hiện tại.

---

## 1. Bật tính năng

`config/system_v10.v1.json`:

```json
"phase4a_advisory_router": {
  "enabled": true,
  "why_not_chosen_peer_n": 8,
  "reason_tags_limit": 12,
  "ranking_validation_windows_hours": [24],
  "include_ranking_validation": true,
  "top_reject_codes_n": 8,
  "top_blocked_list_n": 10,
  "persist_last_path": "storage/system_v10_advisory_last.json"
}
```

Cần **System v10** `enabled: true` và snapshot có **`ranked_opportunities`** (Phase 3 ranking). Nếu không có ranked block, emit bị bỏ qua (không gọi router).

---

## 2. Thuật toán chọn (deterministic)

1. Nếu `execution_scope_top` không rỗng → chọn **phần tử đầu** (đã được sort theo điểm ở Phase 3).
2. Ngược lại, nếu `all_strategy_top` không rỗng → chọn phần tử đầu, gắn cờ `advisory_used_all_strategy_fallback: true` trong panel missed context.
3. Nếu cả hai rỗng → `status: NO_RANKED_CANDIDATE`, `advisory_best_candidate: null` (vẫn có thể ghi log nếu `ranked_opportunities` là dict hợp lệ nhưng list rỗng).

**Không** dùng ranking để reorder execution; chỉ phản ánh thứ tự advisory trên snapshot.

---

## 3. Payload `advisory_decision` (event JSONL)

`log_decision("advisory_decision", payload, symbol=..., strategy_name=..., reason_code="ADVISORY_ROUTER_V1")`

Các trường chính:

| Trường | Ý nghĩa |
|--------|---------|
| `advisory_best_candidate` | `symbol`, `strategy`, `final_opportunity_score`, các score phụ, `top_reason_tags`, `chosen_from_list` |
| `why_not_chosen_for_top_peers` | Với tối đa `why_not_chosen_peer_n` dòng **tiếp theo** trong cùng list nguồn (execution hoặc all-strategy): mỗi peer có `why_not_chosen[]` (vd. `LOWER_FINAL_OPPORTUNITY_SCORE_VS_CHOSEN` + `delta_final`) |
| `execution_reality_vs_advisory` | So khớp **cùng cycle**: `advisory_opened_match` / `advisory_signals_fired_match` theo cặp `(symbol, strategy)`; slim lists `opened_positions_slim`, `signals_fired_slim`; `strategy_scope_in_cycle` |
| `missed_due_to_execution_scope_context` | `top_missed_due_to_execution_scope`, `advisory_used_all_strategy_fallback`, `missed_scope_stronger_than_chosen` (tối đa 5 missed có `final_opportunity_score` **cao hơn** chosen) |
| `ranking_validation_excerpt` | Nếu `include_ranking_validation: true`: subset `build_ranking_validation_report` theo `ranking_validation_windows_hours` (nhãn `24h` / `7d` giống Phase 3.5) |

File mirror: `persist_last_path` (JSON đầy đủ, ghi atomic replace).

---

## 4. Hook runtime

- `core/orchestration/cycle.py` — ngay sau `cycle_execution_summary`, gọi `maybe_emit_phase4a_advisory_decision`.
- Module: `core/system_v10/advisory_router.py`.

---

## 5. Dashboard

**System v10 → Market Scanner**, khi `phase4a_advisory_router.enabled`:

- **Advisory best candidate** — từ `read_last_advisory_decision()`.
- **Execution reality vs advisory** — JSON `execution_reality_vs_advisory`.
- **Missed due to execution scope** — JSON `missed_due_to_execution_scope_context` (đặc biệt khi fallback all-strategy hoặc missed mạnh hơn chosen).

Nếu chưa có file last: chưa có cycle nào emit sau khi bật cờ + có snapshot ranked.

---

## 6. Tests

`tests/test_system_v10_phase4a_advisory_router.py` — deterministic choice, fallback, reality match, excerpt validation, persist roundtrip, empty ranked.

---

## 7. Config mặc định (code)

`core/system_v10/config.py` → `phase4a_advisory_router` (mặc định `enabled: false`).
