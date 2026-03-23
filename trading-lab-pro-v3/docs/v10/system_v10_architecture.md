# System v10 — Kiến trúc Trading Lab

Nguyên tắc: **scanner rộng**, **executor chọn lọc**, **risk bảo vệ nhưng không bóp chết tradability**, **learning advisory-first**.

Tất cả thay đổi hành vi **phải** đi qua cờ `config/system_v10.v1.json` → `"enabled": true` sau khi hoàn thành phase tương ứng trong `system_v10_rollout_plan.md`.

---

## 1. Tầng tổng quan

```mermaid
flowchart TB
  subgraph Scan["Scanner (wide scope)"]
    U[Binance universe / tickers]
    L[Liquidity + pre-rank]
    D[Deep scan klines]
    F[Multi-strategy fit scores]
    R[Opportunity ranking layer]
    O[Scan snapshot / advisory list]
  end
  subgraph Exec["Executor (narrow scope)"]
    E1[Execution symbol list]
    E2[Per-symbol strategy order]
    E3[evaluate + setup validity gates]
    E4[Execution safety gates]
    E5[Portfolio intelligence gates]
    E6[Size + open / reject explicit]
  end
  subgraph Risk["Tradability-first risk"]
    T1[Executable floor — no silent shrink]
    T2[Reject with stage + reason_code]
  end
  subgraph Learn["Learning (advisory)"]
    A[Shadow / proposals / reports]
  end
  U --> L --> D --> F --> R --> O
  O --> E1
  E1 --> E2 --> E3 --> E4 --> E5 --> E6
  E3 & E4 & E5 --> T1
  T1 --> T2
  A -.->|chỉ gợi ý| E4
```

---

## 2. Tách scanner scope khỏi execution scope

| Khái niệm | Trách nhiệm | V9 hiện tại (tham chiếu) |
|-----------|-------------|---------------------------|
| **Scanner scope** | Thu thập + chấm điểm cơ hội đa strategy trên tập symbol rộng (theo budget rate). | `refresh_universe_snapshot`, `strategy_shortlists`, `excluded_samples` |
| **Execution scope** | Danh sách symbol được phép đưa vào `SimulationCycle.run` để xét mở lệnh. | `execution_symbols` + `get_effective_execution_watchlist` |

**V10:** Scanner có thể ghi **scan snapshot** (symbol, scores, rank) **độc lập** khỏi `execution_symbols`. Executor chỉ đọc execution list; dashboard “Market Scanner” đọc scan snapshot + universe summary.

**Không** mặc định đồng nhất “đã scan” = “được đánh” — tránh co hẹp cơ hội quan sát.

---

## 3. Bỏ mặc định MR-only khóa toàn hệ thống

- **Runtime single strategy** (`dashboard_overrides.json` → `single_strategy`) và **governance** (`strategy_runtime_governance.v1.json` → `mean_reversion_only`) là hai nút độc lập; v10 khuyến nghị **không** bật MR-only mặc định cho deploy mới.
- **Cờ v10** không tự sửa các file trên; rollout chỉ **chuẩn hoá** trong doc + template config (example) để operator chủ động.

---

## 4. Opportunity ranking layer (đa chiến lược)

- **Input:** Điểm fit theo strategy (đã có trong universe pipeline + có thể mở rộng), regime, thanh khoản.
- **Output:** Bảng xếp hạng tổng hợp (vd. `max_score`, weighted sum, hoặc Pareto frontier — cấu hình trong `system_v10_config_spec`).
- **Vai trò:** Ưu tiên thứ tự **advisory** và/hoặc thứ tự đánh giá trong executor khi bật phase tương ứng — **không** thay thế gate risk.

---

## 5. Tradability-first risk pipeline

1. **Executable floor**  
   Kích thước sau mọi modifier không được **âm thầm** tụt dưới ngưỡng khả thi (đối chiếu `internal_min_trade_usd` / MR-only floor trong `profit.active.json` — spec chi tiết trong `system_v10_config_spec.md`).

2. **Hành vi mong muốn**  
   - Nếu sau pipeline size < floor **và** policy không cho phép làm tròn lên → **reject** với `reason_code` + **`blocking_stage`** (vd. `SIZING`, `POLICY`).  
   - Không coi “size = 0 hoặc cực nhỏ” là pass im lặng.

3. **Liên quan code hiện có**  
   `pre_brain_tradability_guard`, `tradable_floor_clamp`, `log_decision` — v10 chuẩn hoá **metadata stage** trên mọi reject sau sizing.

---

## 6. Ba nhóm gate

| Nhóm | Mục đích | Ví dụ (ánh xạ tới code/log) |
|------|-----------|------------------------------|
| **Setup validity** | Tín hiệu có đủ điều kiện nghiệp vụ setup không | `candidate_quality`, `strategy.evaluate`, entry zone, MR reversal |
| **Execution safety** | An toàn thực thi / thị trường / bot state | `volatility_guard`, bot-edge, anti-freeze, min notional sàn |
| **Portfolio intelligence** | Danh mục, heat, exploration, consecutive loss | `allocation`, `exploration_quota`, portfolio heat, max concurrent |

**V10:** Mỗi reject nên mang `blocking_stage` thuộc một trong ba nhóm (mapping cụ thể trong rollout Phase 3).

---

## 7. Portfolio allocation

- **Core slots:** Số vị thế / notional dành cho chiến lược “chính” đã kiểm chứng.  
- **Exploration slots:** Giới hạn song song với anti-freeze / `exploration_quota` (`core/portfolio/exploration_quota.py`).  
- **Per-strategy quota:** Trần mở theo `strategy_name` (cấu hình trong spec v10 + `profit.active` allocation nếu cần).

---

## 8. Dashboard v10 (mục tiêu UI)

Khi `system_v10.enabled`:

1. **Market Scanner** — snapshot rộng, shortlist đa strategy, ranking.  
2. **Execution Funnel** — execution_symbols → raw_candidates → signals_fired → opened/rejected (đã có phần lớn từ token scanner health + decision_log).  
3. **Tradability** — floor, clamp, reject theo stage.  
4. **Portfolio Allocation** — core / exploration / per-strategy.  
5. **Learning / Advisory** — gate tuning proposals, shadow outcomes — **chỉ apply khi operator bật** (không auto-apply).

Phase 1: stub + tái sử dụng widget hiện có; Phase 4: hoàn thiện layout.

---

## 9. Learning advisory-only

- Mọi pipeline “tự học” (gate tuning Phase 3, penalty, anti-freeze slope, v.v.) mặc định: **ghi proposal / báo cáo**, `auto_apply_*` = false trong config v10 và trong module tuning hiện có cho đến khi operator xác nhận.

---

## 10. Danh sách file theo module (sẽ chạm khi rollout)

### Config / cờ
- `config/system_v10.v1.json` — cờ `enabled` + merge từng phase  
- `config/system_v10.v1.example.json` — template đầy đủ  
- `dashboard_overrides.json` — không bắt buộc đổi bởi v10  
- `config/strategy_runtime_governance.v1.json` — chính sách strategy (không MR-only mặc định theo khuyến nghị v10)  
- `config/profit.active.json` — floor, allocation (chỉ khi bật sub-flag v10 risk/portfolio)

### Universe / scanner
- `core/universe/service.py` — tách ghi scan snapshot vs execution (Phase 2)  
- `core/universe/watchlist_manager.py` — merge rule execution-only  
- `core/watchlist.py` — `get_effective_execution_watchlist` contract  
- `core/universe/strategy_fit.py`, `rank_symbols_by_best_score` — input cho ranking layer

### Orchestration / executor
- `core/orchestration/cycle.py` — execution list, gate labels, sizing floor reject  
- `core/orchestration/cycle_market.py` — snapshot thị trường theo execution scope

### Risk / profit
- `core/profit/bot_edge_controller.py`, `position_sizer.py`, `volatility_guard.py`  
- `core/observability/penalty_engine.py`, `anti_freeze_*`  
- `core/portfolio/exploration_quota.py`

### Observability
- `core/observability/decision_log.py` — payload `blocking_stage`, `gate_group`  
- `core/observability/token_opportunity_scanner_health.py` — funnel scanner vs execution  
- `core/observability/gate_tuning_*` — advisory contract

### Dashboard / worker
- `apps/dashboard/app.py` — section System v10  
- `apps/worker/runner.py` — optional metrics theo v10

### Tests
- `tests/test_system_v10_config.py` (Phase 1)  
- Tests tích hợp funnel + reject stage (Phase 3–4)

---

## 11. Phụ thuộc ngoài

- Binance rate limits — scanner rộng phải tuân `rate_budget` (`universe_rate_state`, degrade level).  
- SQLite / DB — không bắt buộc schema mới cho Phase 1–2; Phase 3+ có thể thêm cột metadata reject.

---

*Tài liệu này là contract kiến trúc; triển khai lần lượt theo `system_v10_rollout_plan.md`.*
