# Token opportunity scanner health (Universe v9)

Tài liệu mô tả **pipeline dò token tiềm năng** và cách **chứng minh hệ thống đang chạy đúng** bằng dashboard + CLI.  
**Không** tự động sửa config hay hành vi trade — chỉ đọc snapshot, JSONL, và báo cáo.

## Pipeline end-to-end

1. **Binance universe**  
   `refresh_universe_snapshot()` (`core/universe/service.py`): `exchangeInfo` → tập perpetual USDT-M; `ticker/24hr` bulk → index theo base.

2. **Liquidity / denylist filter**  
   `is_eligible_volume` + `min_volume_24h_usd` + `symbol_denylist` → đếm `eligible_liquidity_count` trong snapshot.

3. **Pre-rank**  
   `pre_rank_bases` → `pre_rank_pool_size` (tối đa `max_pre_rank_symbols`).

4. **Deep scan**  
   Kline 1h (và 15m cho top N theo rate budget) → `build_features_from_klines` → `score_symbol_all` / `pass_threshold` theo từng strategy.

5. **Pass strategy (fit)**  
   Symbol có ít nhất một strategy vượt ngưỡng → góp vào `dynamic_candidates_passing_any_strategy_n`; có thể bị lọc thêm khi **single-strategy mode** (`dynamic_candidates_filtered_by_scope_count`).

6. **Shortlist theo strategy**  
   `build_strategy_shortlists` → `strategy_shortlists` trong snapshot (mean_reversion, trend_following, …).

7. **Diversity + sticky**  
   `diversify_ordered_bases`, `stabilize_dynamic_ranked` → thứ tự `dynamic_ranked`.

8. **Merge → execution_symbols**  
   `merge_execution_symbols` + manual overrides → `execution_symbols`, `execution_details`, `dynamic_symbols` / `manual_symbols`.

9. **Worker cycle** (`SimulationCycle.run`)  
   Input symbols = effective execution list (`get_effective_execution_watchlist` → `execution_symbols` khi Universe v9 bật).  
   Trong cycle: `evaluated_strategy_rows_total` → `raw_candidates_count` / `candidate_rows_after_strategy_filter` → `signals_fired_*` → risk/gates → `opened_*` / `rejected_*`.  
   Mỗi cycle ghi `cycle_execution_summary` vào `data/decision_log.jsonl`.

10. **entry_opened / entry_rejected**  
    Cùng file `decision_log.jsonl` — lệnh thật / từ chối sau toàn bộ gate.

## Nguồn dữ liệu quan sát

| Nguồn | Nội dung |
|--------|-----------|
| `data/universe_snapshot.json` | Funnel tĩnh mới nhất: eligible, pre_rank, deep scan, scored, passing fit, shortlists, execution |
| `data/universe_acceptance_events.jsonl` | `universe_refresh` + `cycle_tick` (rollup 24h/7d) |
| `data/decision_log.jsonl` | `cycle_execution_summary`, `entry_opened`, `entry_rejected` |

## Bốn tình huống diễn giải (tóm tắt)

- **Scanner không chạy** — `universe.active.json` `enabled: false`, hoặc 24h không có sự kiện `universe_refresh` trong JSONL dù engine bật (worker / `acceptance_events_enabled`).  
- **Scanner chạy nhưng không có candidate** — `scored_symbols_n == 0` (rate budget / lỗi kline), hoặc có scored nhưng `dynamic_candidates_passing_any_strategy_n == 0` (không ai vượt ngưỡng strategy).  
- **Scanner chạy, có candidate / execution list, nhưng bị gate sau scan** — `execution_symbols` không rỗng; trong `decision_log` có `raw_candidates` hoặc `signals_fired` nhưng `opened` thấp và `rejected` / `entry_rejected` cao.  
- **Scanner chạy và có mở lệnh** — `opened_count` trong summary hoặc sự kiện `entry_opened` trong cửa sổ thời gian.

## CLI

```bash
python scripts/report_token_opportunity_scanner_health.py
python scripts/report_token_opportunity_scanner_health.py --compact
```

JSON gồm: `funnel_from_snapshot`, `acceptance_rollups` (24h/7d), `decision_log_windows`, `strategy_shortlist_symbol_counts`, top reason codes / symbols, `scenario_flags`, `final_interpretation`.

## Dashboard

Mục **Token opportunity scanner — Universe health & funnel** (trang chính): Universe health, funnel snapshot, shortlist counts, rollup 24h/7d, top block sau shortlist, top symbols, hộp diễn giải.

## Code

- `core/observability/token_opportunity_scanner_health.py` — build report  
- `scripts/report_token_opportunity_scanner_health.py` — CLI  
- `tests/test_token_opportunity_scanner_health.py` — unit tests
