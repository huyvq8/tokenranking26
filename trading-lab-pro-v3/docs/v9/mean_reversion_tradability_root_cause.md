# Mean reversion: tín hiệu có nhưng không mở lệnh — root cause & sửa

## Tóm tắt root cause

1. **UAI — `REDUCED_TOO_MUCH_BY_POLICY` / final ~2.5 USD vs `required_min_usd` 12**  
   - Pipeline: risk engine → volatility guard → dynamic sizing (confidence × regime × strategy weight × heat) → combo mult → **Brain V4 policy sizing** (`size_multiplier`, stress trong DEFENSIVE, optional per-symbol cap) → **bot edge `risk_multiplier`** (DEFENSIVE = **0.4** trong `config/bot_edge_modes.v1.json`) → penalty tier → anti-freeze exploration → risk ceiling / under-risk lift → (mới) **tradable floor clamp** → notional cap.  
   - Với `single_strategy = mean_reversion`, sàn nội bộ dùng **`mr_only_min_trade_usd` = 12** (`effective_internal_min_trade_usd` trong `core/risk/sizing_reject_diagnosis.py`).  
   - Điểm then chốt: tín hiệu **đạt ngưỡng bot edge** (score > min) **không đồng nghĩa** size còn đủ sau khi nhân policy + DEFENSIVE 0.4 — dễ tụt xuống ~2.5 USD và bị từ chối post-sizing.  
   - Phân loại cũ dùng `len(mod_breakdown) > 0` làm “brain active” — trong thực tế `apply_policy_size_breakdown` **luôn** trả dict có key → mọi reject đều bị gắn mác policy dù thực tế chủ yếu là **bot_edge**.

2. **PIPPIN — `ENTRY_COOLDOWN` 900s**  
   - Cooldown theo symbol/strategy; adaptive re-entry trước đây hiếm khi đưa về `allow_strict` (chỉ khi vẫn `delay` + `REENTRY_DELAY_DEFAULT` + trend trong [0.4, 0.62] + `pullback`).  
   - Kể cả khi có `allow_strict`, `entry_timing` vẫn áp **`strict_min_signal_score` = 0.72** — cao hơn nhiều so với floor MR (~0.55), nên **allow_strict hiệu dụng ≈ 0** với mean reversion.

## Pipeline sizing (entry_rejected post-sizing)

| Bước | Trường log / biến | Ghi chú |
|------|-------------------|---------|
| Risk engine | `post_risk_engine_usd` | `_risk_assess_entry` |
| Volatility | `after_volatility_guard_usd` | `size_after_vol` |
| Dynamic | `after_dynamic_sizing_usd`, `sizing_stage_diagnostics` | confidence × regime × strategy × heat |
| Combo | `after_combo_rounded_usd`, `entry_combo_mult` | combo performance |
| Brain V4 | `pre_brain_v4_policy_usd` → `post_policy_usd`, `policy_modifier_breakdown` | `apply_policy_size_breakdown` |
| Bot edge | `after_bot_edge_usd`, `bot_edge_risk_mult` | DEFENSIVE 0.4 |
| Penalty tier | `after_penalty_tier_usd`, `penalty_tier_mult` | `penalty_tier_size_mult` |
| Anti-freeze | `after_anti_freeze_usd` | exploration / anti-freeze mult |
| Risk ceiling / under-risk | `after_under_risk_usd` | `apply_risk_ceiling_and_under_risk_floor` |
| Tradable clamp | `after_tradable_clamp_usd`, `tradable_floor_clamp_meta` | **mới** |
| Notional cap | `after_notional_cap_usd`, `notional_cap` | guardrails % equity |
| Exchange | `exchange_qty_preview` | min qty / min notional / rounding |

**Log structured mới:** `post_sizing_modifier_chain`, `primary_compressor_stage`, `sizing_reject_classification` (trong `sizing_trace` của `entry_rejected`).

## Thay đổi logic (an toàn)

- **`tradable_floor_clamp_when_viable`** (`config/profit.active.json`): nếu **pre–brain** đã ≥ `eff_min_trade_usd` nhưng sau modifier < min, **kéo lại tới floor** (≤ cash, ≤ risk ceiling, ≤ pre–brain nếu bật cap), chỉ khi **signal score ≥ bot edge min** cho strategy/mode.  
- **Phân loại reject:** `primary_compressor_stage` thực tế (`brain_v4_policy_below_tradable`, `bot_edge_below_tradable`, …), sửa heuristic `brain_active`.  
- **Re-entry MR:** `mean_reversion_adaptive` trong `config/adaptive_reentry.v1.json` — `allow` + cooldown hiệu lực rút (vd. 240s) khi score đủ và **không** fast SL.  
- **`strict_min_signal_score_by_strategy.mean_reversion`** — nới ngưỡng bypass `allow_strict` trong `entry_timing` (vd. 0.58).

## Config gợi ý (tăng opened_count, kiểm soát fast stop)

- Giữ **clamp** bật; theo dõi `risk_efficiency_ratio` trên `entry_opened`.  
- Nếu vẫn quá ít lệnh: tăng nhẹ **`modes.DEFENSIVE.risk_multiplier`** (vd. 0.4 → 0.45–0.5), **không** hạ `min_signal_score` trước khi có mẫu.  
- Re-entry: giữ `target_cooldown_seconds` 240–360 cho MR; **tắt** `mean_reversion_adaptive` nếu thấy churn sau fast SL (đã bảo vệ bằng `not_after_fast_sl`).  
- `mr_only_min_trade_usd`: chỉ hạ khi equity/sàn cho phép — hạ trực tiếp làm tăng lệnh nhỏ và noise.

## Nguồn sự thật `dashboard_overrides.json`

- Path cố định: `core/dashboard_overrides_io.py` → `trading-lab-pro-v3/dashboard_overrides.json`.  
- Worker: `get_effective_*` / cycle đọc file khi cần.  
- Dashboard: `st.json` trong expander + `compute_runtime_effective_snapshot` — **mtime là lúc render**; snapshot có thể lệch file disk nếu sửa tay rồi chưa rerun — đã ghi chú trong caption `runtime_effective_snapshot`.

## Ví dụ log before / after (minh họa)

### Before (UAI — hành vi cũ)

- `reason_code`: `REDUCED_TOO_MUCH_BY_POLICY`  
- `blocking_stage`: `brain_v4_policy_and_or_bot_edge_after_viable_size` (mơ hồ)  
- `final_size_usd` ~ 2.51, `required_min_usd` 12  
- Thiếu `post_sizing_modifier_chain` / `primary_compressor_stage`

### After (UAI — cùng kịch bản, có clamp + trace)

- `post_sizing_modifier_chain.after_bot_edge_usd`: ví dụ 6.32  
- `primary_compressor_stage`: `bot_edge_below_tradable` **hoặc** `brain_v4_policy_below_tradable` (đúng tầng đầu tiên &lt; 12)  
- Nếu `pre_brain_v4_usd` ≥ 12, score đạt bot edge min, cash/ceiling đủ:  
  - `tradable_floor_clamp_meta.clamp_applied`: true, `to_usd`: 12  
  - Lệnh có thể **đi tiếp tới `entry_opened`** thay vì `entry_rejected`

### PIPPIN (cooldown)

- **Before:** mọi sự kiện adaptive annotate là `delay`, `allow_strict` log = 0; effective cooldown 900.  
- **After:** với MR + score ≥ 0.58 + exit không phải fast SL → `reentry_reason_code` có thể là `REENTRY_MR_ADAPTIVE_SHORT_COOLDOWN`, `cooldown_effective_seconds` 240 (vẫn chặn nếu `time_since_last_exit` &lt; 240).

## Danh sách file đã sửa / thêm

| File |
|------|
| `core/risk/tradable_floor_clamp.py` (mới) |
| `core/risk/sizing_reject_diagnosis.py` |
| `core/orchestration/cycle.py` |
| `core/risk/adaptive_reentry_gate.py` |
| `core/signals/entry_timing.py` |
| `core/runtime_effective_snapshot.py` |
| `config/profit.active.json` |
| `config/adaptive_reentry.v1.json` |
| `tests/test_sizing_reject_diagnosis.py` |
| `tests/test_tradable_floor_clamp.py` (mới) |
| `tests/test_adaptive_reentry_gate.py` |
| `docs/v9/mean_reversion_tradability_root_cause.md` (tài liệu này) |
