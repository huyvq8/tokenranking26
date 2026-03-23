# Pre-brain tradability guard — sizing path (audit)

Khi `PRE_BRAIN_TRADABILITY_GUARD` là top reject, nguyên nhân gần như luôn là **`pre_brain_v4_usd`** (size sau combo + dynamic sizing) **dưới** `required_floor_usd` hoặc tỷ lệ **`pre / post_risk_engine`** **dưới** `pre_brain_min_shrink_ratio`.

## Thứ tự thực tế trong `cycle` (long, sau khi signal qua edge pipeline)

```text
volatility_guard (block → VOLATILITY_GUARD_BLOCK; reduce → nhân size)
  → risk engine approve → post_risk_engine_usd
  → size_after_vol (sau reduce volatility)
  → apply_dynamic_sizing: confidence × regime × strategy_weight × portfolio_heat
  → entry_combo_mult (combo < 1 làm nhỏ thêm)
  → pre_brain_v4_usd (= final_size_usd trước Brain V4 / modifier)
  → pre_brain_tradability_guard_check
```

## Công thức guard (`core/risk/sizing_reject_diagnosis.py`)

1. **`required_floor_usd`** = `max(effective_min_trade_usd, pre_brain_min_trade_floor_when_risk_valid)` khi floor config có set.
2. Nếu `pre_brain_v4_usd < required_floor` → trigger **`below_min_trade_floor`**.
3. Nếu `pre_brain_v4_usd / post_risk_engine_usd < pre_brain_min_shrink_ratio` → trigger **`below_min_shrink_ratio`** (xếp chồng multiplier quá mạnh).

`effective_min_trade_usd` tới từ `effective_internal_min_trade_usd` (gồm MR-only floor, exchange min, v.v.) — xem `cycle` + `core/risk/...`.

## Nút config chính (`config/profit.active.json`)

| Khu vực | Khóa | Tác dụng lên pre-brain |
|--------|------|-------------------------|
| Volatility | `volatility_guard.atr_block_pct` | ATR/price ≥ → **chặn** hẳn (không tới sizing). |
| Volatility | `atr_reduce_pct`, `atr_reduce_size_pct` | ATR/price ≥ reduce → **thu nhỏ** `post_risk` trước dynamic sizing → dễ dưới floor / shrink. |
| Volatility | `change_24h_reduce_*` | Giảm size khi \|24h\| lớn. |
| Sizing | `pre_brain_tradability_guard.pre_brain_min_trade_floor_when_risk_valid` | Tăng sàn USD so với min hiệu lực → **chặn sớm** hơn. |
| Sizing | `pre_brain_min_shrink_ratio` | Tỷ lệ tối thiểu pre/post risk; **giảm** giá trị này = cho phép nén mạnh hơn trước khi reject. |
| Sizing | `confidence_multipliers*`, `regime_scores*`, `strategy_weight` | Tất cả nhân vào trước pre-brain. |
| Combo | `entry_combo_mult` từ combo edge | `< 1` thu nhỏ ngay trước guard. |

## Gợi ý vận hành

- Xem `pre_brain_sizing_chain` trong payload `entry_rejected` để biết **`largest_pre_brain_compressor`** (volatility vs regime vs weight vs combo).
- Nới **vol** khi log volatility reduce/block chiếm ưu thế; nới **floor/shrink** khi ratio shrink hoặc floor là thủ phạm — tránh nới đồng thời mạnh (rủi ro size nhỏ / quá nén).
