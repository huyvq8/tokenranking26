# System v10 — Phase 4b: Advisory vs execution outcome comparison (read-only)

**Mục tiêu:** với mỗi event `advisory_decision` trong `decision_log.jsonl`, tính **proxy return** sau các horizon cố định (15m / 1h / 4h khi bật và khi đủ tuổi mẫu), rồi so:

- **Advisory:** `advisory_best_candidate` (symbol, strategy)
- **Execution:** ưu tiên cặp đầu trong `opened_positions_slim`, không có thì `signals_fired_slim` (cùng payload Phase 4a)

**Không** đổi routing hay sizing; chỉ đọc log + (tuỳ chọn) Binance klines.

---

## 1. Bật tính năng

`config/system_v10.v1.json`:

```json
"phase4b_advisory_outcome_comparison": {
  "enabled": true,
  "horizons_minutes": [15, 60, 240],
  "tie_epsilon_pct": 0.00015,
  "max_advisory_events": 200,
  "klines_limit": 120,
  "max_missed_outperform_samples": 50
}
```

Cần log có event **`advisory_decision`** (Phase 4a). Dashboard chỉ gọi báo cáo khi `enabled: true`.

---

## 2. Proxy return (cùng khung nến với horizon)

Với mỗi horizon:

| Nhãn | Interval Binance | Khoảng thời gian |
|------|------------------|------------------|
| `15m` | `15m` | 900s |
| `1h` | `1h` | 3600s |
| `4h` | `4h` | 14400s |

Công thức (direction-agnostic, **không** phản ánh long/short hay PnL lệnh):

1. **Anchor close:** close của nến **cuối cùng** có `close_time <= t0` (`t0` = `emitted_at_unix` trong payload, fallback `ts` dòng log).
2. **Horizon close:** close của nến **cuối cùng** có `close_time <= t0 + horizon`.
3. `return_proxy = (horizon_close - anchor_close) / anchor_close`.

Nếu thiếu nến / API lỗi → leg đó `null` → bucket **`no_comparison`** cho horizon đó.

**Maturity:** nếu `now < t0 + horizon` thì horizon đó gắn **`not_yet_mature`** (không so beats).

Dữ liệu: `BinanceClient().get_klines(symbol, interval, limit)` (Futures rồi Spot — giống phần còn lại của project).

---

## 3. So sánh advisory vs execution

Với mỗi horizon đã mature và có đủ dữ liệu:

| Kết quả | Điều kiện |
|---------|-----------|
| `advisory_beats` | `advisory_return > execution_return + tie_epsilon` |
| `execution_beats` | `execution_return > advisory_return + tie_epsilon` |
| `tie` | \|chênh\| ≤ epsilon |
| `no_comparison` | Không có execution candidate **hoặc** một trong hai return null |

**Execution candidate:** Phase 4a đã chuẩn hoá trong `execution_reality_vs_advisory` (opened trước, signals sau).

---

## 4. Báo cáo (`build_advisory_outcome_comparison_report`)

Module: `core/system_v10/advisory_outcome_comparison.py`

- **`overall` / horizon:** `advisory_beats_execution_count`, `execution_beats_advisory_count`, `tie_count`, `no_comparison_count`, `not_yet_mature_count`, `cases_included`
- **Breakdown:**
  - `breakdown_by_advisory_strategy`: key = strategy của advisory (hoặc `unknown`)
  - `breakdown_by_regime`: từ payload `cycle_execution_summary` **liền trước** cùng chuỗi log: `bot_edge.execution_band` + `selected_mode` (hoặc `unknown`)
  - `breakdown_by_scope_fallback`: `fallback_true` / `fallback_false` theo `missed_due_to_execution_scope_context.advisory_used_all_strategy_fallback`
- **Missed outperform:** từ `missed_scope_stronger_than_chosen`, với mỗi mục tính return proxy; nếu `missed_return > advisory_return + eps` và (không có execution **hoặc** `missed_return > execution_return + eps`) → ghi một dòng vào `missed_due_to_scope_outperformed` (capped bởi `max_missed_outperform_samples` trong output; tổng số trong `missed_due_to_scope_outperformed_total_n`)

---

## 5. Dashboard

**System v10 → Market Scanner** (khi `phase4b_advisory_outcome_comparison.enabled`): block **Phase 4b** — overall, breakdown, bảng missed outperform, expander raw JSON.

---

## 6. Tests

`tests/test_system_v10_phase4b_advisory_outcome_comparison.py` — `forward_close_to_close_return`, matching execution/advisory từ payload, báo cáo với `klines_fetcher` giả lập (deterministic).

---

## 7. Hạn chế

- Proxy là **% chuyển động giá**, không phải hiệu quả chiến lược hay hướng vào lệnh.
- Nhiều strategy / nhiều tín hiệu trong một cycle: execution chỉ lấy **một** candidate đại diện (opened đầu tiên hoặc signal đầu tiên) như Phase 4a đã ghi.
- Regime phụ thuộc thứ tự log; nếu thiếu `cycle_execution_summary` trước advisory → `unknown`.
