# Execution layer v2 — policy, funnel, telemetry

Tài liệu mô tả lớp **`execution_policy`** (feature-flag), đường **soft-pass / rescue** có kiểm soát, và **dashboard funnel** — không thay thế toàn bộ risk/sizing, mặc định **tắt** để giữ hành vi cũ.

---

## 1. Vấn đề đích (tóm tắt)

- Rất nhiều `signals_fired` nhưng ít `opened` → tắc ở entry timing, cooldown, pre-brain tradability, sizing min, risk.
- Ranking/advisory “chọn tốt” nhưng execution vẫn reject → cần **tier** ưu tiên có telemetry, không bypass an toàn cứng.

---

## 2. Feature flag & config

| File | Vai trò |
|------|---------|
| `config/execution_policy.v1.json` | `enabled: false` mặc định — bật khi rollout |
| `core/execution/execution_policy.py` | Load policy, tier, soft-pass, cooldown bypass, rescue |

Khi `enabled: false`:

- `resolve_execution_priority_tier` → luôn `normal`
- Soft-pass / bypass / rescue → không kích hoạt

---

## 3. `execution_priority_tier`

- **`normal`**: mặc định.
- **`strong`**: `confidence` ≥ `tier_thresholds.strong_min_confidence` **hoặc** `effective_signal_score` ≥ `strong_min_effective_signal_score` (nếu > 0).
- **`top_priority`**: cặp `(symbol, strategy)` khớp `advisory_best_candidate` trong `storage/system_v10_advisory_last.json` và `final_opportunity_score` ≥ `top_priority_min_advisory_score` (cần Phase 4a đã emit).

---

## 4. Entry timing — 3 tầng (trong policy)

Legacy vẫn là pass/fail nhị phân. Khi policy **bật**:

| Tầng | Hành vi |
|------|---------|
| **strict_pass** | Đạt confirmation như cũ |
| **soft_pass** | `ENTRY_WEAK_BODY` / `ENTRY_LOW_VOLUME_SPIKE` bị nới nếu tier ∈ `allow_tiers` và `effective_signal_score` đủ ngưỡng → `EntryTimingResult.ok=True`, `pass_tier=soft` |
| **reject** | Giữ reject như cũ |

Telemetry: event `execution_policy_trace`, `reason_code=EXECUTION_POLICY_SOFT_PASS`.

**Hard safety:** không soft-pass các lỗi extended candle / chase / VWAP — chỉ hai gate confirmation do config MR thường chặn.

---

## 5. Cooldown bypass (có trần)

- Chỉ tier **`top_priority`**
- `effective_signal_score`, `planned_r_multiple` tối thiểu theo config
- Tối đa **`max_bypasses_per_symbol_per_window`** trong **`window_seconds`** (in-process; một worker một bộ đếm)

Telemetry: `execution_policy_trace`, `reason_code=EXECUTION_POLICY_COOLDOWN_BYPASS`.

---

## 6. Pre-brain tradability rescue

Khi guard fail với trigger **`below_min_trade_floor`**:

- Chỉ tier **`top_priority`**
- `pre_brain_v4_usd` phải ≥ `max(eff_min * hard_min_mult_vs_eff, rescue_floor_usd)` và < `required_floor` ban đầu → **cho qua** thay vì reject

Telemetry: `execution_policy_trace`, `reason_code=PRE_BRAIN_TRADABILITY_RESCUE`.

**Hard safety:** không bao giờ cho qua nếu `pre_brain` dưới `eff_min * hard_min_mult_vs_eff`.

---

## 7. Sizing trace (đã có)

Chuỗi pre-brain: `build_pre_brain_sizing_chain_log`, `build_sizing_stage_diagnostics` trong `core/risk/sizing_reject_diagnosis.py`. v2 không thay thế; chỉ khuyến nghị log thêm `execution_priority_tier` qua `signal._execution_priority_tier` khi debug.

---

## 8. Decision log — events mới

| Event | Khi nào |
|--------|---------|
| `execution_policy_trace` | Soft-pass entry, cooldown bypass, pre-brain rescue |

`reason_code` trên dòng log: `EXECUTION_POLICY_SOFT_PASS`, `EXECUTION_POLICY_COOLDOWN_BYPASS`, `PRE_BRAIN_TRADABILITY_RESCUE`.

---

## 9. Dashboard & funnel

`core/observability/execution_funnel_report.py` + block trong **Token opportunity scanner**:

- Tổng Σ candidates / signals / opened (24h)
- % signal→open
- Số cycle `signals>0` & `opened=0`
- Top `entry_rejected` reasons
- **SYSTEM ALERT** + **Gợi ý hành động** (heuristic)

---

## 10. Kill switch — nguồn sự thật

Chỉ `dashboard_overrides.json` qua `get_effective_kill_switch_enabled` / `get_effective_kill_switch_r_threshold` (`core/config.py`). UI sidebar đã ghi chú rõ.

---

## 11. Rollout khuyến nghị

1. Paper 24–48h với `execution_policy.enabled: false` — chỉ xem funnel + alerts.
2. Bật `enabled: true`, giữ ngưỡng tier/advisory cao; theo dõi `execution_policy_trace` và tỷ lệ open.
3. Không hạ `hard_min_mult_vs_eff` dưới ~0.9 trừ khi chấp nhận size rất nhỏ.
4. Song song điều chỉnh `entry_timing.v1.json` và `profit.active.json` nếu vẫn nghẽn cổng confirmation.

---

## 12. Tests

`tests/test_execution_policy.py` — merge config, tier, soft-pass gate, rescue, funnel smoke.
