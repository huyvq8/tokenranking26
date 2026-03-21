# Re-entry Analytics Dashboard v1 — Cursor-ready Spec

## 1. Mục tiêu

Xây dashboard để đo hiệu quả của Adaptive Re-entry Gate.

Trả lời được:
- Re-entry có đang giúp tăng PnL không?
- allow_strict có quá aggressive không?
- block có đang bỏ lỡ cơ hội không?
- cooldown đang được tối ưu hay chưa?

---

## 2. Data source

Dùng từ decision log hiện tại:

Required fields:
- reentry_decision
- reentry_reason_code
- cooldown_base_seconds
- cooldown_effective_seconds
- reentry_override_applied
- previous_trade_exit_reason
- previous_trade_realized_r
- time_since_last_exit_seconds
- symbol
- strategy

Optional (nếu có):
- trade_id
- outcome (TP/SL/BE)
- realized_r_final

---

## 3. Aggregation windows

- 24h
- 7d

---

## 4. Core metrics

### 4.1 Decision distribution

```text
allow
allow_strict
block
delay
```

---

### 4.2 Strict bypass performance

```text
allow_strict_total
allow_strict_win
allow_strict_loss
allow_strict_win_rate
```

---

### 4.3 Missed continuation rate

Definition:
- decision = block
- within N bars → price reaches TP level or > +0.5R

Output:
```text
missed_continuation_rate
```

---

### 4.4 Revenge prevention rate

Definition:
- decision = block
- nếu vào lệnh thì sẽ hit SL

Output:
```text
revenge_prevention_rate
```

---

### 4.5 Cooldown effectiveness

```text
avg_base_cooldown
avg_effective_cooldown
cooldown_reduction_ratio
```

---

## 5. Breakdown views

### By strategy
- mean_reversion
- trend_following
- breakout_momentum
- liquidity_sweep_reversal

### By symbol (top N)

### By exit reason
- tp
- sl
- be

---

## 6. Dashboard layout

## Section A — Summary
- decision distribution
- strict win rate
- missed continuation rate
- revenge prevention rate

## Section B — Cooldown
- avg base vs effective
- histogram cooldown

## Section C — Strategy breakdown

## Section D — Raw logs (expand)

---

## 7. CLI support

```bash
python scripts/report_reentry_analysis.py --hours 24
python scripts/report_reentry_analysis.py --hours 168 --replay --replay-max 40
python scripts/report_reentry_analysis.py --hours 24 --db-strict --replay
```

Output JSON:

```json
{
  "decision_distribution": {},
  "strict_performance": {},
  "missed_continuation_rate": 0.32,
  "revenge_prevention_rate": 0.61,
  "cooldown_stats": {}
}
```

---

## 7b. Implementation (repo)

| Thành phần | Vị trí |
|------------|--------|
| Aggregation + replay helpers | `core/observability/reentry_analytics.py` |
| CLI | `scripts/report_reentry_analysis.py` |
| Streamlit | `apps/dashboard/app.py` — section **Re-entry analytics (Adaptive Gate v1)** |
| Log fields (reject) | `entry_rejected` với `ENTRY_COOLDOWN` / `ADAPTIVE_REENTRY_STRICT_FAIL`: payload gồm `entry_price`, `stop_loss`, `take_profit`, `planned_r_multiple` + các field re-entry từ `evaluate_entry_timing` |
| Log fields (open) | `entry_opened` / `ENTRY_OPENED_SHORT`: merge re-entry từ timing + `open_trade_id` để join DB cho strict win rate |

`missed_continuation_rate` / `revenge_prevention_rate`: chỉ khi bật forward replay (long, 1h klines); mẫu = các reject có `reentry_decision == block` và đủ mức giá trong log.

### 7c. Kết luận vận hành (`adaptive_reentry_assessment`)

Hàm `assess_adaptive_reentry()` trả về một trong:

| Giá trị | Ý nghĩa (heuristic v1) |
|---------|-------------------------|
| `insufficient_sample` | Chưa đủ sự kiện re-entry hoặc thiếu cả replay đủ mẫu và strict đã đóng |
| `too_strict` | Replay: `missed_continuation_rate` cao (chặn trong khi giá sau đó đi thuận) |
| `too_loose` | Replay: `revenge_prevention_rate` thấp + missed thấp; hoặc strict win rate thấp khi đủ mẫu đóng |
| `healthy` | Các chỉ số trong ngưỡng chấp nhận |

Ngưỡng mặc định: `DEFAULT_ASSESSMENT_THRESHOLDS` trong `reentry_analytics.py` (`min_reentry_events`, `min_replay_sample`, `min_strict_closed`, …).

### 7d. Tách theo strategy family

`build_reentry_family_summaries()` / `by_strategy_family` trong `build_reentry_report`: bốn nhóm cố định — **mean_reversion** (MR), **trend_following** (trend), **breakout_momentum** (breakout), **liquidity_sweep_reversal** (sweep) — mỗi nhóm có aggregate, strict performance, replay (nếu có `fetch_klines`), và `adaptive_reentry_assessment` riêng.

---

## 8. Future extensions (v2)

- auto tuning thresholds
- reinforcement learning
- per-strategy adaptive cooldown

---

## 9. Kết luận

Dashboard này biến Adaptive Re-entry từ:

"logic thông minh"

thành:

"logic đo được