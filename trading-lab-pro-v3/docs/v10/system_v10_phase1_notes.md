# System v10 — Phase 1 (triển khai)

Nguyên tắc: **`system_v10.enabled: false`** → không ghi taxonomy vào log, không ghi `system_v10_scan_snapshot.json`, cycle summary reject sample không có field `v10_*`. Hành vi mở lệnh / sizing / routing **không đổi**.

---

## Bật Phase 1 observability

`config/system_v10.v1.json`:

```json
{
  "version": 1,
  "enabled": true,
  "observability": { "emit_gate_taxonomy_in_logs": true },
  "scanner": { "persist_scan_snapshot_path": "data/system_v10_scan_snapshot.json" }
}
```

Tắt taxonomy nhưng giữ snapshot (hiếm khi cần): `emit_gate_taxonomy_in_logs: false`.

---

## 1) Scan snapshot (scanner vs execution)

File: `data/system_v10_scan_snapshot.json` (sau mỗi lần universe refresh thành công, chỉ khi `enabled: true`).

**Ví dụ payload (rút gọn):**

```json
{
  "version": 1,
  "written_at_unix": 1730000000,
  "source_universe_updated_at_unix": 1729999990,
  "scanner": {
    "comment": "All-strategy market view (shortlists + funnel counts) — không bằng execution list",
    "strategy_shortlists": {
      "mean_reversion": ["BTC", "ETH"],
      "trend_following": ["SOL"],
      "breakout_momentum": [],
      "liquidity_sweep_reversal": []
    },
    "eligible_liquidity_count": 110,
    "pre_rank_pool_size": 50,
    "scored_symbols_n": 24,
    "dynamic_candidates_passing_any_strategy_n": 23
  },
  "execution_scope": {
    "comment": "Symbol được merge cho cycle execution (logic v9 hiện tại)",
    "execution_symbols": ["BTC", "ETH", "SOL"],
    "manual_symbols": ["BTC"],
    "dynamic_symbols": ["ETH", "SOL"],
    "execution_details": []
  }
}
```

---

## 2) Funnel + `entry_rejected` taxonomy

Tab **Execution Funnel** (dashboard v10) gộp:

- `funnel_from_snapshot` / `decision_log_windows` từ `token_opportunity_scanner_health`
- `entry_rejected_v10_rollup_24h` từ `rollup_entry_rejects_v10`

**Ví dụ rollup:**

```json
{
  "entry_rejected_matched_n": 42,
  "v10_gate_group_counts": {
    "setup_validity": 18,
    "execution_safety": 15,
    "portfolio_intelligence": 8,
    "unknown": 1
  },
  "tradability_floor_tag_count": 6
}
```

Dòng log **cũ** không có `v10_*` trong payload: rollup **suy ra** từ `reason_code` khi đọc lại.

---

## 3) Tradability attribution

Mỗi `entry_rejected` (khi bật emit) có thêm trong **payload**:

- `v10_gate_group`: `setup_validity` | `execution_safety` | `portfolio_intelligence`
- `v10_blocking_stage`: nhánh chi tiết (vd. `TRADABILITY_FLOOR`, `BOT_EDGE`, `CAPACITY`)
- `v10_tradability_attribution`: `none` | `floor` | `exchange_min` | `policy_squeeze`

**Ví dụ payload (sau `log_decision`):**

```json
{
  "reason": "Below internal min after sizing chain",
  "reason_code": "PRE_SIZING_BELOW_MIN_EXECUTABLE",
  "v10_gate_group": "execution_safety",
  "v10_blocking_stage": "TRADABILITY_FLOOR",
  "v10_tradability_attribution": "floor"
}
```

`cycle_execution_summary.rejected_symbols_sample[]` cũng được gắn cùng các key trên khi v10 bật + `emit_gate_taxonomy_in_logs`.

---

## Module code

| Module | Vai trò |
|--------|---------|
| `core/system_v10/gate_taxonomy.py` | Map `reason_code` → gate group + stage |
| `core/system_v10/scan_snapshot.py` | Ghi/đọc scan snapshot |
| `core/system_v10/decision_tail_v10.py` | Rollup từ `decision_log.jsonl` |
| `core/observability/decision_log.py` | Enrich payload `entry_rejected` |
| `core/orchestration/cycle.py` | Enrich `rejected_symbols_sample` |
| `core/universe/service.py` | Gọi `maybe_write_system_v10_scan_snapshot` sau refresh |

---

## Tests

- `tests/test_system_v10_gate_taxonomy.py` — mapping cố định
- `tests/test_system_v10_phase1_behavior.py` — config off/on, snapshot, log shape
