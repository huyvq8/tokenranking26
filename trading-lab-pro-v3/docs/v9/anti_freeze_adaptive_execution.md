# 🧠 Anti-Freeze Adaptive Execution System (v1)

## 🎯 Mục tiêu

Thiết kế lại pipeline để bot **không bao giờ rơi vào trạng thái “freeze”**:
- signals_fired = 0
- opened = 0
- trong khi market vẫn có dữ liệu hợp lệ

Bot phải luôn:
- duy trì khả năng quan sát
- có mức trade thăm dò (exploration)
- học từ cả trade và reject

---

# 1. Kiến trúc tổng thể

## 3 tầng chính

### A. Candidate Generation
Sinh ứng viên từ strategy (KHÔNG siết quá sớm)

Output:
- symbol
- strategy_family
- regime
- side
- candidate_score_raw
- planned_R
- metadata (body, volume, vwap distance...)

⚠️ Không reject ở tầng này trừ lỗi dữ liệu

---

### B. Evaluation Layer

Mỗi gate phải trả về:
- pass
- soft_fail
- hard_fail

Ví dụ gate:
- entry quality (body, volume)
- context (VWAP, regime)
- volatility guard
- bot_edge
- risk engine

Output:
- penalty_points
- hard_fail_reason (nếu có)
- soft_fail_reasons[]

---

### C. Execution Decision

Map sang tier:

| Tier | Action |
|------|-------|
| A | open normal |
| B | open reduced size |
| C | shadow / delay |
| D | reject |

---

# 2. Penalty-based Gating (thay cho hard filter)

## ❌ Không dùng
- nhiều điều kiện if → reject

## ✅ Dùng

Mỗi lỗi → penalty

Ví dụ:
- weak_body → -0.08
- low_volume → -0.06
- far_from_vwap → -0.05
- low_R → -0.07

Tổng hợp:

```python
final_score = base_score - penalty_sum
```

Mapping:
- score >= 0.6 → Tier A
- 0.5–0.6 → Tier B
- 0.4–0.5 → Tier C
- <0.4 → reject

---

# 3. Exploration Floor (bắt buộc)

## Nguyên tắc
Bot LUÔN có khả năng trade nhỏ để học

## Điều kiện bật exploration
- chưa hit kill switch
- không vi phạm risk cứng
- không lỗi data/exchange

## Đặc điểm lệnh exploration
- size = 10–25% normal
- TP/SL chặt hơn
- không scale-in
- ưu tiên BTC/ETH/SOL

---

# 4. Bot Edge: từ Cliff → Slope

## ❌ Hiện tại
score < threshold → block toàn bộ

## ✅ Thiết kế mới

| Score | Mode |
|------|------|
| >=0.62 | normal |
| 0.56–0.62 | slightly defensive |
| 0.50–0.56 | reduced size |
| 0.44–0.50 | exploration only |
| <0.44 | shadow only |

---

# 5. Hard Stop vs Soft Defense

## Hard stop (block tuyệt đối)
- kill switch hit
- data lỗi
- exchange desync
- margin risk

## Soft defense (KHÔNG được block hết)
- giảm size
- giảm số lệnh
- tăng nhẹ threshold

---

# 6. Strategy-family Policy

## Mean Reversion
- không yêu cầu đồng thời tất cả điều kiện mạnh
- nếu thiếu reversal → downgrade Tier, không reject

## Trend Following
- focus continuation
- tránh chase

## Breakout
- ưu tiên expansion + volume

## Liquidity Sweep
- cần reclaim + wick structure

---

# 7. No-Trade Watchdog

## Trigger
- 2h không có signal
- hoặc 4h không có candidate pass
- hoặc 8h không open lệnh

## Recovery Ladder

### Stage 1
- giảm threshold 5–10%

### Stage 2
- cho phép Tier C mở lệnh nhỏ

### Stage 3
- bỏ bớt entry filter phụ

### Stage 4
- exploration mode (TTL 60–120 phút)

---

# 8. Runtime TTL Override

## Không sửa config gốc

Ví dụ:
```json
{
  "bot_edge_min_score_override": 0.51,
  "expires_at": "+90m",
  "reason": "no_trade_watchdog"
}
```

---

# 9. Shadow Mode (giữa reject và open)

## Thay vì reject hoàn toàn

Ghi lại:
- entry giả định
- TP/SL
- outcome sau 15m / 1h

## Mục tiêu
- đo missed opportunity
- phát hiện overblocking

---

# 10. Reject Learning

Mỗi reject cần ghi:
- reason
- expected R
- outcome sau đó

Tính:
- overblocking score
- protection value

---

# 11. Metrics chống freeze

Dashboard cần thêm:

- raw_candidates
- soft_blocked
- hard_blocked
- shadow_candidates

Nếu:
- raw cao
- hard_block cao
→ đang bị freeze do policy

---

# 12. Portfolio Anti-Freeze

## Allocation
- 60% exploitation
- 15% exploration
- 25% reserve

## Rule
- mỗi strategy phải có quota tối thiểu
- top liquidity luôn có slot

---

# 13. Acceptance Criteria

Bot KHÔNG được:
- signals_fired = 0
- opened = 0
- trong > 4h
- khi market vẫn có thanh khoản

Phải:
- có exploration trades
- hoặc có shadow activity

---

# 14. Checklist triển khai

## Cần thêm module
- candidate_tiering
- penalty_engine
- watchdog_service
- runtime_override_store
- shadow_trade_recorder

## Cần sửa
- bot_edge logic
- entry gates (hard → soft)
- strategy evaluate output

---

# 15. Implementation status (repo)

| Phase | Nội dung | Vị trí / ghi chú |
|-------|-----------|------------------|
| **0** | Metrics `raw_candidates_count`, `anti_freeze.*`, `freeze_hint` | `anti_freeze_metrics.py`, `cycle_execution_summary`, dashboard |
| **1** | TTL `relaxed_min_signal_score` | `runtime_override_store.py` → `storage/anti_freeze_overrides.json`, hook trong `effective_min_signal_score` |
| **2** | Penalty + tier scaffold | `penalty_engine.py`; chưa nối từng gate |
| **3** | No-trade watchdog | `no_trade_watchdog.py` — 3 trigger (2h zero fired / 8h no open / 4h stale candidates), ladder `stages[]`, `hours_stale_candidates`, `persistent.watchdog_last_stage` |
| **4** | Edge slope / band | `anti_freeze_edge_slope.py`, `edge_slope.enabled` trong config |
| **5** | Shadow log + đếm + follow-up (tắt mặc định) | `shadow_trade_recorder.py`; `cycle.py` gọi khi `BOT_EDGE_MIN_SCORE` + `shadow_mode.enabled`; `shadow_candidates_count` trong summary; `shadow_outcome_followup.py` + `shadow_mode.followup_enabled` |
| **6** | Portfolio 60/15/25 | `portfolio_targets_pct` trong config — chưa auto capital_split |
| **7** | Tests | `tests/test_anti_freeze.py` |
| **8** | TTL store v2 + exploration TTL | `runtime_override_store.py` — giữ `persistent` khi hết hạn relax; `exploration_force_expires_at` / `exploration_size_mult` |
| **9** | Exploration size mult (watchdog + allowlist) | `cycle.py` sau `bot_edge.risk_multiplier`; `exploration_symbols_allowlist` |
| **10** | MR downgrade thay reject | `mean_reversion.downgrade_instead_of_reject` trong `anti_freeze.v1.json` → `MR_REVERSAL_DOWNGRADED`, `anti_freeze_post_size_mult`, tắt scale-in tùy config |
| **11** | Reject learning + cảnh báo 4h (dashboard) | `reject_learning` trong payload; `stale_candidate_freeze_warning` → `app.py` |
| **12** | Penalty + tier trên gate thật | `penalty_engine.gates` (pass/soft/hard); `_apply_entry_edge_pipeline` + `CANDIDATE_LOW_PLANNED_R`; `finalize_entry_penalty_path`; log `entry_gate_soft_fail` / `PENALTY_TIER_REJECT` |
| **13** | Decision path thống nhất | `entry_decision_path.py`: gate_events → penalty aggregate → tier → `penalty_tier_size_mult` / `exploration_quota_tag` / `entry_decision_trace` |
| **14** | Exploration quota danh mục | `exploration_quota.py` + `thesis_metadata_json.exploration_slot`; `exploration_quota` trong config (concurrent + % notional); áp trước `signals_fired` |

**Config:** `config/anti_freeze.v1.json`.

---

# 16. Gaps đã đóng (bổ sung)

- Watchdog đa tầng + trigger “stale candidates” khớp §7/§8.
- Shadow wiring từ cycle + số liệu trong `cycle_execution_summary`.
- Exploration floor qua TTL store + allowlist symbol.
- MR: tùy chọn downgrade (size nhỏ) thay vì reject cứng.
- Dashboard: cảnh báo 4h khi có raw candidates nhưng không có `signals_fired` trong cửa sổ.
- Penalty engine trên entry timing, context gates (theo map trong config), planned R; tier B/C giảm size; tier D reject.
- Quota exploration (slot + notional) tách khỏi “exploitation” theo tag lúc mở lệnh.

**Chưa làm / follow-up:** auto điều chỉnh `capital_split` core/fast theo `portfolio_targets_pct` (reserve/exploitation %) — chỉ mới có quota exploration + gợi ý % trong config.

---

# 17. Rollout (gợi ý vận hành)

1. **MR `downgrade_instead_of_reject`:** giữ `false` mặc định; bật paper trước, chỉ MR, symbol thanh khoản tốt; theo dõi 24h/7d: số downgrade, open rate, win rate, avg R, fast stopout rate. Nếu open tăng nhẹ mà fast stopout tăng mạnh → downgrade đang quá lỏng.
2. Theo dõi **stale-candidate freeze warning** + **shadow outcomes** trước khi siết penalty.
3. Bật **`penalty_engine.enabled`** trên paper, tinh chỉnh `gates.*.penalty`, rồi live.
4. Bật **`exploration_quota.enabled`** sau khi penalty ổn (tránh khó phân tích nghẽn).
5. Cuối cùng mới tự động hóa **capital split** theo 60/15/25 nếu cần.

**Paper MR downgrade — 4 chỉ số tối thiểu:** số candidate downgrade, số lệnh mở từ downgrade, fast-stopout rate (so MR baseline), avg R / expectancy so với MR không downgrade.

---

# 18. Gate code coverage (bắt buộc trước khi coi penalty đã phủ)

- **Registry mã runtime:** `core/observability/gate_code_registry.py` — liệt kê `CONTEXT_GATE_*` / `ENTRY_*` thực sự emit từ `entry_context_gates.py` / `entry_timing.py`.
- **Config:** `penalty_engine.gates` + `soft_reason_codes` trong `anti_freeze.v1.json` đã đồng bộ với registry (bỏ mã không tồn tại runtime như `CONTEXT_GATE_RECENT_MOVE` / `CONTEXT_GATE_NATIVE` cũ).
- **Báo cáo 24h / 7d:** `python scripts/report_gate_penalty_coverage.py` (tuỳ `--log`, `--json`). Output gồm:
  - `mapped_seen_to_config` — mã đã thấy và có trong `gates`
  - `seen_but_not_in_penalty_gates` — **khi bật penalty vẫn hard** → ưu tiên bổ sung `gates` hoặc sửa registry nếu là mã mới
  - `in_penalty_gates_but_not_seen_in_window` — chưa gặp trong cửa sổ (có thể bình thường)
  - `context_seen_not_in_registry` — **mã lạ** so với registry → cần cập nhật code registry + config

---

# 19. Tier B/C — theo dõi outcome (DB)

- Mỗi lệnh mở: `thesis_metadata_json.penalty_tier_at_entry` (+ optional `penalty_aggregate_at_entry`) từ `entry_decision_trace` (kể cả penalty tắt → tier **A**).
- Script: `python scripts/report_penalty_tier_outcomes.py [--portfolio ...] [--hours 168] [--json out.json]`
- Đọc: `n`, win rate, avg PnL, avg realized R, fast-stopout rate (proxy SL trong N phút) **theo tier** — so A vs B vs C vs `legacy_none`.

---

# 20. Exploration quota động (bước kế tiếp, chưa code)

Hướng mở rộng khi quota đã bật ổn:

- Scale theo **bot_edge / execution band** (normal → quota exploration nhỏ).
- Scale theo **drawdown equity** (drawdown cao → thu hẹp exploration).
- Scale theo **freeze_type** / stale-candidate signal (overblocking → nới quota nhẹ).

Hiện chỉ có quota **tĩnh** (`max_concurrent` + `% notional`).

---

# 🚀 Kết luận

Bot thông minh KHÔNG phải bot chọn kèo đẹp nhất.

Mà là bot:
- luôn hoạt động
- luôn học
- luôn thích nghi

Trạng thái “không trade” trong market bình thường = BUG hệ thống, không phải feature.

