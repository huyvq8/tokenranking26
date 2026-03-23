# System v10 — Phase 2 (market scanner tách execution scope)

## Mục tiêu

- **`system_v10_scan_snapshot.json`** phản ánh **all-strategy market view** ngay cả khi runtime đang `single_strategy` (MR-only, v.v.).
- **Merge / `execution_symbols` / routing mở lệnh** giữ nguyên v9 — chỉ thêm tính toán song song + file quan sát.
- **Không** đổi sizing, risk pipeline, hay `profit.active.json`.

## Cờ

`config/system_v10.v1.json`:

- `"enabled": true` — ghi snapshot (và taxonomy Phase 1 trên log).
- `"scanner": { "phase2_all_strategy_market_view": true }` — trong refresh universe, sau mỗi symbol deep scan, chấm điểm **cả 4 strategy** cho bản market; bản execution vẫn dùng `score_symbol_all(..., single_mode)`.

Tắt Phase 2 nhưng giữ snapshot tối thiểu: `phase2_all_strategy_market_view: false` (không có `scored_rows_all_strategies` → không emit block market vs execution trong snapshot; file vẫn ghi với `all_strategy_shortlists` = như universe).

Khi `single_mode` bật nhưng không có dual rows (phase2 tắt hoặc lỗi), `build_phase2_market_view_kwargs` trả `{}` để **không** giả all-strategy từ scores thiếu.

## Luồng code

1. `core/universe/service.py` — nếu `_v10_phase2_rows` (v10 on + phase2 + `single_mode`): lưu `scored_rows_all_strategies` song song `scored_rows`.
2. `build_phase2_market_view_kwargs` — `build_strategy_shortlists(..., single_strategy=None)` + `rank_symbols_by_best_score(..., None)` trên `scored_rows_all_strategies`.
3. `maybe_write_system_v10_scan_snapshot` — schema `version: 2`, khối `scanner` gồm:
   - `all_strategy_shortlists` / `shortlist_by_strategy` (market)
   - `execution_scoped_shortlists` (giống shortlist trên `universe_snapshot` khi scoped)
   - `universe_snapshot_strategy_shortlists` (bản trên file universe — luôn execution-scoped khi single_mode)
   - `symbol_set_diff` — chênh union shortlist vs `execution_symbols`
   - `freshness.age_seconds_snapshot_vs_universe_ts`

## Ví dụ payload (rút gọn)

```json
{
  "version": 2,
  "written_at_unix": 1730100000,
  "source_universe_updated_at_unix": 1730099990,
  "freshness": {
    "age_seconds_snapshot_vs_universe_ts": 10,
    "comment": "written_at − universe updated_at_unix (cùng refresh batch → thường nhỏ)"
  },
  "scanner": {
    "schema_phase": 2,
    "all_strategy_shortlists": {
      "mean_reversion": ["BTC", "ETH"],
      "trend_following": ["SOL"],
      "breakout_momentum": ["DOGE"],
      "liquidity_sweep_reversal": []
    },
    "execution_scoped_shortlists": {
      "mean_reversion": ["BTC", "ETH"],
      "trend_following": [],
      "breakout_momentum": [],
      "liquidity_sweep_reversal": []
    },
    "symbol_set_diff": {
      "union_market_shortlists_n": 4,
      "union_execution_scoped_shortlists_n": 2,
      "execution_symbols_n": 5,
      "only_in_market_shortlist_union": ["DOGE", "SOL"],
      "only_in_execution_scoped_shortlist_union": [],
      "in_market_union_not_in_execution_symbols": ["DOGE"],
      "in_execution_symbols_not_in_market_union": ["XRP"]
    },
    "market_ranked_top_symbols": ["BTC", "ETH", "SOL", "DOGE"]
  },
  "execution_scope": {
    "execution_symbols": ["BTC", "ETH", "XRP", "ADA", "SOL"],
    "manual_symbols": ["BTC"],
    "dynamic_symbols": ["ETH", "XRP", "ADA", "SOL"]
  }
}
```

## Checklist quan sát (máy local)

1. `enabled: true`, worker chạy đủ để có universe refresh.
2. Kiểm tra `data/system_v10_scan_snapshot.json`: `freshness.age_seconds...` nhỏ sau refresh; `written_at_unix` cập nhật đều theo `refresh_seconds`.
3. Khi `single_strategy_mode_active` trên universe summary: `all_strategy_shortlists.trend_following` (v.v.) có thể **khác rỗng** trong khi `execution_scoped_shortlists.trend_following` rỗng.
4. Dashboard → System v10 → **Market Scanner**: bảng diff + age.
5. **Funnel**: `raw_candidates` / `signals_fired` / `opened` vẫn khớp `cycle_execution_summary` (chỉ đọc log).
6. **Tradability**: rollup `v10_gate_group` từ `entry_rejected`.

## Tests

- `tests/test_system_v10_phase2_scope.py` — diff, `build_phase2_market_view_kwargs`, v10 off → kwargs rỗng.
