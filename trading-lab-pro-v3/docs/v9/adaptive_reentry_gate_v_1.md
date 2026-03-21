# Adaptive Re-entry Gate v1 — Cursor-ready Spec

## 1. Mục tiêu

Thay thế cơ chế `ENTRY_COOLDOWN` tĩnh bằng một hệ thống **Adaptive Re-entry Gate** có khả năng:

- Phân biệt **cơ hội continuation tốt** vs **market nguy hiểm/chop**
- Quyết định **có nên vào lại lệnh sau khi vừa đóng vị thế hay không**
- Điều chỉnh cooldown một cách **động, theo ngữ cảnh**, thay vì cố định theo thời gian

---

## 2. Vấn đề hiện tại

Hiện hệ thống:

```text
Trade close → ENTRY_COOLDOWN (fixed seconds) → block entry
```

Nhược điểm:

- Không phân biệt TP đẹp vs SL xấu
- Không hiểu continuation vs chop
- Bỏ lỡ re-entry tốt
- Không tránh được revenge trade đúng nghĩa

---

## 3. Kiến trúc mới

### Module mới

```
core/risk/adaptive_reentry_gate.py
```

### API chính

```python
def evaluate_reentry(
    symbol: str,
    strategy: str,
    side: str,
    previous_trade: dict,
    current_context: dict,
    new_signal: dict,
) -> dict:
```

---

## 4. Input chi tiết

### previous_trade

- exit_reason (tp / sl / be / manual / proactive_exit)
- realized_r
- hold_seconds
- mfe_r
- mae_r
- exit_price
- entry_price
- exit_timestamp

### current_context

- regime
- volatility_level
- trend_strength
- structure_state (continuation / pullback / breakdown)
- volume_profile

### new_signal

- signal_score
- planned_r
- direction
- strategy
- confirmation_strength

---

## 5. Output

```json
{
  "decision": "allow | allow_strict | delay | block",
  "cooldown_effective_seconds": 120,
  "reason_code": "REENTRY_ALLOWED_CONTINUATION",
  "details": {
    "previous_exit_reason": "take_profit",
    "market_context": "trend_continuation",
    "risk_level": "medium"
  }
}
```

---

## 6. Logic cốt lõi

### A. Allow early (continuation tốt)

Điều kiện:
- previous exit = TP hoặc close profit tốt
- trend_strength cao
- signal_score >= previous
- không có dấu hiệu exhaustion

Hành vi:
- giảm cooldown xuống 30–120s
- decision = allow

---

### B. Block / Extend cooldown (nguy hiểm)

Điều kiện:
- SL nhanh (hold_seconds thấp)
- mae cao
- volatility spike bất thường
- signal yếu

Hành vi:
- cooldown = 2x–3x base
- decision = block hoặc delay

---

### C. Allow nhưng siết điều kiện

Điều kiện:
- market chưa rõ ràng
- signal trung bình

Hành vi:
- decision = allow_strict
- yêu cầu:
  - signal_score cao hơn threshold
  - planned_r lớn hơn

---

## 7. Strategy-aware

### Mean Reversion
- yêu cầu reversal confirmation mạnh hơn
- SL gần → dễ bị trap → cooldown dài hơn

### Trend Following
- continuation → cho phép re-entry nhanh

### Breakout
- nếu breakout fail → block lâu
- nếu breakout giữ được → allow nhanh

### Sweep Reversal
- fail → block
- reclaim mạnh → allow

---

## 8. Logging / Observability

Thêm fields vào decision log:

- previous_trade_exit_reason
- previous_trade_realized_r
- reentry_decision
- reentry_reason_code
- cooldown_base_seconds
- cooldown_effective_seconds
- time_since_last_exit_seconds
- reentry_override_applied

---

## 9. Dashboard

Hiển thị:

- số lần bị cooldown block
- số lần allow sớm
- top reentry reject reasons
- avg cooldown effective

---

## 10. Backward compatibility

Nếu config:

```json
"adaptive_reentry_enabled": false
```

→ fallback về logic cũ:

```
ENTRY_COOLDOWN fixed
```

---

## 11. Config đề xuất

```json
{
  "adaptive_reentry_enabled": true,
  "base_cooldown_seconds": 900,
  "min_cooldown_seconds": 30,
  "max_cooldown_seconds": 1800,
  "continuation_threshold": 0.6,
  "danger_threshold": 0.3
}
```

---

## 12. Kết luận

Hệ mới phải chuyển từ:

```
Time-based cooldown → Decision-based re-entry
```

Tức là:

> Không hỏi "đã đủ thời gian chưa" mà hỏi "market hiện tại có đáng vào lại không".

---

## 13. Implementation (repo)

| Thành phần | Vị trí |
|------------|--------|
| Config | `config/adaptive_reentry.v1.json` (`adaptive_reentry_enabled`, cooldown bounds, strict thresholds, strategy multipliers) |
| Gate logic | `core/risk/adaptive_reentry_gate.py` — `fetch_previous_trade_for_reentry`, `build_current_context`, `build_new_signal_dict`, `evaluate_reentry` |
| Entry pipeline | `core/signals/entry_timing.py` — trong `evaluate_entry_timing`, block cooldown: nếu adaptive bật + có `db` + `portfolio_id` + `signal` và tồn tại **close gần nhất** cùng `symbol`+`strategy`, dùng **thời điểm exit** và `cooldown_effective_seconds` từ gate; `decision=allow_strict` trong cửa sổ cooldown chỉ **cho qua** khi `signal_score` / `planned_r` đạt ngưỡng strict. Ngược lại vẫn dùng `storage/entry_cooldown.json` (`get_last_entry_utc`) như cũ. |
| Cycle wiring | `core/orchestration/cycle.py` — `_apply_entry_edge_pipeline(..., db=..., portfolio_id=...)` truyền xuống `evaluate_entry_timing`. |
| Tests | `tests/test_adaptive_reentry_gate.py` |

Backward compatibility: `adaptive_reentry_enabled: false` hoặc thiếu `db` / `portfolio_id` / `signal` → chỉ áp dụng cooldown cố định theo `entry_timing` như trước.

