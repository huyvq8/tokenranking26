# Universe Engine v9 — hợp đồng dữ liệu + phase triển khai

## Nguồn truth

| Vai trò | Đường dẫn |
|--------|-----------|
| Bật/tắt + tham số merge | `config/universe.active.json` (`enabled: false` mặc định) |
| Snapshot thực thi (atomic write) | `data/universe_snapshot.json` |
| Manual chính thức (khi v9 bật) | `data/manual_watchlist_overrides.json` |
| Legacy / import | `storage/watchlist.txt` — mirror khi Lưu từ dashboard; không còn là nguồn execution khi `enabled: true` và snapshot hợp lệ |

## Luồng

1. Worker: job ~180s gọi `refresh_universe_if_enabled()` (bulk ticker + exchangeInfo + merge).
2. Mỗi cycle: `get_effective_execution_watchlist()` đọc snapshot nếu v9 bật; ngược lại giữ hành vi MR + `watchlist.txt`.
3. Discovery không dùng N× `ticker/24hr` theo symbol; dùng một GET không tham số symbol.

## Schema overrides (tối thiểu)

```json
{
  "version": 1,
  "entries": [
    { "symbol": "BTC", "mode": "always_include" }
  ]
}
```

`mode`: `always_include` | `prefer_include` | `normal`. Nếu file thiếu → fallback đọc symbol từ `watchlist.txt` (Phase 1).

## Phase 2–4 (đã gộp trong code)

| Phase | Nội dung |
|-------|----------|
| **2** | Deep scan 1h (+ 15m subset), `feature_builder`, `strategy_fit` (MR/trend/breakout/sweep), `strategy_shortlists` trong snapshot |
| **3** | `rate_budget` (degrade 0–2), `hysteresis` (`data/universe_sticky_state.json`), `data/universe_rate_state.json`, cảnh báo snapshot stale trong dashboard |
| **4** | `diversity` theo `config/correlation_sectors.v1.json` (`diversity_max_per_sector`) |

CLI: `python scripts/report_universe.py` / `--refresh` để in snapshot JSON.

## Phase 4.5 — HTTP telemetry (429 + weight)

- Mọi GET Binance trong `core/market_data/client.py` gọi `record_binance_http_response`.
- Mỗi lần `refresh_universe_snapshot`: `binance_http_tick_begin()` → … → `consume_binance_http_tick()`; kết quả nằm trong snapshot `http_telemetry` (`binance_tick_window` + `binance_global`).
- `had_429` trong rate budget lấy từ tick window (sát thực tế hơn chỉ đếm kline fail).

## Acceptance KPI (rollout)

- File: `data/universe_acceptance_events.jsonl` (`acceptance_events_enabled` trong `universe.active.json`).
- Worker: mỗi cycle ghi `cycle_tick`; mỗi universe refresh ghi `universe_refresh`.
- Dashboard: rollup 24h / 7d trong expander Universe; hàm `rollup_acceptance_window(hours=...)`.
