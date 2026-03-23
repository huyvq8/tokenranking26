# System v10 — Kế hoạch rollout (Phase 1 → 4)

**Quy tắc vàng:** Không đổi hành vi giao dịch khi `config/system_v10.v1.json` có `"enabled": false`. Mỗi phase có thể thêm code **behind sub-flag** hoặc chỉ observability cho đến khi bật cờ tương ứng.

---

## Phase 0 (đã xong — foundation)

- [x] `docs/v10/system_v10_architecture.md`  
- [x] `docs/v10/system_v10_config_spec.md`  
- [x] `docs/v10/system_v10_rollout_plan.md` (file này)  
- [x] `config/system_v10.v1.json` (`enabled: false`)  
- [x] `config/system_v10.v1.example.json`  
- [x] `core/system_v10/config.py` — `load_system_v10_config()`, `is_system_v10_enabled()`  
- [x] Dashboard: block “System v10” **chỉ hiển thị khi** `enabled: true` (stub)  
- [x] `tests/test_system_v10_config.py`

---

## Phase 1 — Contract + observability (không đổi execution) — **đã triển khai**

**Mục tiêu:** Chuẩn hoá từ vựng, log, doc; vẫn chạy y như v9 khi `enabled: false`.

| Việc | Module / file | Trạng thái |
|------|----------------|------------|
| Taxonomy `reason_code` → `v10_gate_group` / `v10_blocking_stage` / tradability tag | `core/system_v10/gate_taxonomy.py` | ✅ |
| Enrich `entry_rejected` payload (chỉ khi v10 on + `observability.emit_gate_taxonomy_in_logs`) | `core/observability/decision_log.py` | ✅ |
| Enrich `rejected_symbols_sample` trong `cycle_execution_summary` | `core/orchestration/cycle.py` | ✅ |
| Scan snapshot tách scanner vs execution scope | `core/system_v10/scan_snapshot.py`, `core/universe/service.py` | ✅ |
| Rollup 24h từ decision_log | `core/system_v10/decision_tail_v10.py` | ✅ |
| Dashboard v10 tabs Scanner / Funnel / Tradability (read-only) | `apps/dashboard/app.py` | ✅ |
| Ghi chú + ví dụ payload | `docs/v10/system_v10_phase1_notes.md` | ✅ |
| Tests mapping + config off/on | `tests/test_system_v10_gate_taxonomy.py`, `tests/test_system_v10_phase1_behavior.py` | ✅ |

**Exit criteria:** CI xanh; `enabled: false` → không ghi v10 fields vào log, không ghi scan snapshot.

---

## Phase 2 — Tách scanner snapshot khỏi execution list — **đã triển khai (market view)**

**Mục tiêu:** Snapshot ghi **all-strategy market view** song song execution-scoped shortlist; merge / `execution_symbols` không đổi.

| Việc | File | Trạng thái |
|------|------|------------|
| Chấm điểm `scored_rows_all_strategies` (4 strategy) khi v10 + phase2 + `single_mode` | `core/universe/service.py` | ✅ |
| `build_phase2_market_view_kwargs` + `maybe_write` schema v2 + `symbol_set_diff` | `core/system_v10/scan_snapshot.py` | ✅ |
| Dashboard Scanner: age, market vs execution shortlists, diff | `apps/dashboard/app.py` | ✅ |
| Ghi chú + ví dụ payload | `docs/v10/system_v10_phase2_notes.md` | ✅ |
| Tests scope separation | `tests/test_system_v10_phase2_scope.py` | ✅ |

**Exit criteria:** Khi `single_mode` bật, `all_strategy_shortlists` trong scan snapshot có thể khác `execution_scoped_shortlists`; `execution_symbols` vẫn từ merge v9.

**Chưa làm (Phase 2+ / tương lai):** `scanner.use_wide_symbol_universe` — mở rộng tập symbol scan ngoài pre_rank (rate budget).

---

## Phase 3 — Opportunity ranking (advisory, snapshot) — **đã triển khai**

| Việc | File | Trạng thái |
|------|------|------------|
| Layer điểm strategy / tradability / execution_readiness / penalty / portfolio / final | `core/system_v10/opportunity_ranking.py` | ✅ |
| `market_scored_rows_for_v10` dùng chung Phase 2+3 | `core/system_v10/scan_snapshot.py` | ✅ |
| Ghi `ranked_opportunities` + snapshot `version` 3 | `maybe_write_system_v10_scan_snapshot` | ✅ |
| Gọi sau Phase 2 extras | `core/universe/service.py` | ✅ |
| Dashboard Scanner / Funnel | `apps/dashboard/app.py` | ✅ |
| Doc + ví dụ payload | `docs/v10/system_v10_phase3_notes.md` | ✅ |
| Tests deterministic + off | `tests/test_system_v10_phase3_ranking.py` | ✅ |

**Cờ:** `phase3_opportunity_ranking.enabled`. **`execution.apply_opportunity_ranking`** phải giữ `false` cho đến rollout routing riêng.

---

## Phase 3.5 — Ranking validation vs execution (read-only) — **đã triển khai**

| Việc | File | Trạng thái |
|------|------|------------|
| Báo cáo 24h/7d: nhóm `all_strategy_top` / `execution_scope_top` / `missed_due_to_execution_scope` | `core/system_v10/ranking_validation.py` | ✅ |
| Dashboard: Ranking validation, Top-ranked but blocked, Missed due to scope | `apps/dashboard/app.py` | ✅ |
| Doc + tests | `docs/v10/system_v10_phase35_ranking_validation.md`, `tests/test_system_v10_phase35_ranking_validation.py` | ✅ |

**Cờ:** `phase35_ranking_validation.enabled` (mặc định tắt). Không thay đổi routing cycle.

---

## Phase 3b (tương lai) — Ranking + taxonomy gate + tradability reject

**Mục tiêu:** Opportunity ranking (đa strategy); mọi reject sau sizing có stage; cấm silent below floor khi bật `risk_tradability.forbid_silent_below_floor`.

| Việc | File |
|------|------|
| Ranking layer (từ score universe + optional live quote) | `core/system_v10/ranking.py` (mới) hoặc mở rộng `strategy_fit` |
| Ánh xạ gate → `setup_validity` / `execution_safety` / `portfolio_intelligence` | `cycle.py` + registry nhỏ |
| Reject explicit thay vì size → 0 im lặng | `cycle.py`, sizer chain |

**Exit criteria:** Unit test: scenario size < floor → `entry_rejected` với `reason_code` + `blocking_stage`; không mở lệnh.

---

## Phase 4a — Advisory router (read-only mỗi cycle) — **đã triển khai**

| Việc | File |
|------|------|
| Chọn `advisory_best_candidate` + peers + reality vs cycle | `core/system_v10/advisory_router.py` |
| Hook sau `cycle_execution_summary` | `core/orchestration/cycle.py` |
| Dashboard (last advisory file) | `apps/dashboard/app.py` |
| Doc + tests | `docs/v10/system_v10_phase4a_advisory_router.md`, `tests/test_system_v10_phase4a_advisory_router.py` |

**Cờ:** `phase4a_advisory_router.enabled` (mặc định tắt). Không đổi execution.

---

## Phase 4b — Advisory vs execution outcome comparison (read-only) — **đã triển khai**

| Việc | File |
|------|------|
| Proxy return 15m/1h/4h + beats / breakdown / missed outperform | `core/system_v10/advisory_outcome_comparison.py` |
| Dashboard | `apps/dashboard/app.py` |
| Doc + tests | `docs/v10/system_v10_phase4b_advisory_outcome_comparison.md`, `tests/test_system_v10_phase4b_advisory_outcome_comparison.py` |

**Cờ:** `phase4b_advisory_outcome_comparison.enabled` (mặc định tắt). Phụ thuộc log `advisory_decision` (Phase 4a).

---

## Phase 4 — Portfolio allocation UI + Learning advisory shell

**Mục tiêu:** Dashboard v10 đủ 5 khối; per-strategy quota + core/exploration hiển thị; learning chỉ proposal.

| Việc | File |
|------|------|
| Tab Portfolio + nối `exploration_quota`, allocation | `app.py`, `profit` config đọc read-only |
| Tab Learning: link scripts report gate tuning, không nút “apply” mặc định | `app.py` |
| Tài liệu vận hành “bật v10 production” | `docs/v10/system_v10_architecture.md` (mục vận hành) |

**Exit criteria:** Operator có thể vận hành chỉ bằng dashboard + CLI; `learning.auto_apply_tuning` luôn false trên template production cho đến khi có quy trình riêng.

---

## Thứ tự bật cờ (khuyến nghị)

1. `enabled: true` sau Phase 1 + test staging.  
2. Bật lần lượt: `scanner.*` → `phase3_opportunity_ranking.enabled` → `risk_tradability.enabled` → `portfolio_allocation.enabled`.  
3. **Không** bật `learning.auto_apply_tuning` trên production cho đến khi có runbook.

---

## Rủi ro & giảm thiểu

| Rủi ro | Giảm thiểu |
|--------|------------|
| Rate limit Binance | Scanner rộng luôn chịu `rate_budget` / degrade |
| Funnel phình cycle time | Execution list hẹp không đổi; scan async hoặc chu kỳ riêng |
| Regress sizing | Feature flag từng layer; so sánh `cycle_execution_summary` trước/sau |
