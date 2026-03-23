# Pre-brain tradability: vì sao `mean_reversion` chết trước Brain V4 / clamp

Tài liệu này giải thích **đường sizing trước `apply_policy_size_breakdown` (Brain V4)**, vì sao `pre_brain_v4_usd` có thể **đã dưới `effective_min_trade_usd` (vd. 12 USD)** dù **tradable-floor-clamp** và observability **post-sizing** đã có — và clamp **cố ý không chạy** trong trường hợp đó.

**Không tự động đổi config** trong repo từ tài liệu này.

---

## 1. Dấu hiệu bạn mô tả — map sang code

| Quan sát | Ý nghĩa trong code |
|----------|-------------------|
| `first_stage_below_tradable = pre_brain_v4` | Trong `build_post_sizing_modifier_chain` (`core/risk/sizing_reject_diagnosis.py`), giá trị USD sau bước **dynamic + combo** (trước Brain V4) đã **&lt; `effective_min_trade_usd`**. |
| `primary_compressor_stage = pre_brain_already_below_tradable` | `infer_primary_compressor_blocking_stage`: `pre_modifier_usd` &lt; floor **trước** mọi lớp policy / bot_edge / penalty / clamp. |
| `final_size_usd ~ 2.31–2.33`, `required_min_usd = 12` | Chuỗi sau brain (DEFENSIVE `risk_multiplier` 0.4, v.v.) gần như **không phải nguyên nhân gốc**: notional đã bé **trước** brain; các bước sau chỉ giữ hoặc làm bé thêm. |
| Tradable-floor-clamp **không cứu** | `apply_tradable_floor_clamp_when_viable` (`core/risk/tradable_floor_clamp.py`): nếu `pre_brain_v4_usd + ε < eff_min` → `clamp_skipped: pre_brain_below_effective_min` — **không nâng size**. Clamp chỉ dùng khi pre-brain **đã đạt** floor nhưng sau policy/bot-edge tụt xuống. |
| `bot_edge_score` &lt; `min_signal_score` (MR) | Gate bot edge **thường** từ chối **trước** sizing (`cycle.py`). Nếu vẫn thấy `entry_rejected` có đầy đủ `sizing_trace`, cần đối chiếu **cùng một lần chạy** (score tại gate vs score log sau), hoặc tín hiệu khác symbol (vd. UAI vs PIPPIN). |

### 1.1 `reason_code` vs `blocking_stage` (classifier hiện tại)

`classify_post_sizing_reject` (`sizing_reject_diagnosis.py`):

- Luôn gắn `primary_compressor_stage` (từ `infer_primary_compressor_blocking_stage`).
- Khi `pre_modifier_usd < 0.95 × eff_min`, `viable_pre_brain` = false → **không** vào nhánh trả `REDUCED_TOO_MUCH_BY_POLICY` vì “policy sau viable pre-brain”.
- Trong trường hợp đó, **`reason_code` thường là `BELOW_INTERNAL_MIN_TRADE_USD`** và `blocking_stage` = `below_internal_min_trade_usd`.

Nếu bạn vẫn thấy **`REDUCED_TOO_MUCH_BY_POLICY`** kèm `pre_brain` thấp, có thể là **bản build cũ**, log tổng hợp, hoặc UI đang hiển thị **`primary_compressor_stage`** cùng một cụm với reason khác. **Nguồn sự thật:** `sizing_trace.sizing_reject_classification` trong `entry_rejected`.

---

## 2. Trace đầy đủ pipeline **pre-brain** (MR entry)

Thứ tự trong `core/orchestration/cycle.py` (nhánh mở long/MR sau khi qua các gate entry khác):

### Bước 0 — Cơ sở vốn và risk % (đầu vào RiskEngine + estimate)

| Thành phần | Nguồn | Ghi chú |
|------------|--------|---------|
| **Equity / risk capital** | `effective_risk_capital_usd(portfolio.capital_usd)` | Đồng nhất scale-in; nếu 0 → `settings.default_capital_usd`. Với capital split: `cap_quick` = `core` hoặc `fast` slice (`cs_mgr`). |
| **risk_pct thực tế** | `override_risk_pct` từ `profit_cfg.sizing.base_risk_pct`, profile `risk_per_trade_pct`, hoặc `settings.default_risk_pct` | Gán vào `rp_quick` trong cycle. |
| **Available cash** | `portfolio.cash_usd` hoặc Binance `get_available_balance_usd` | Trần `min(available, …)` khi tính size. |

### Bước 1 — `RiskEngine.assess` (`core/risk/engine.py`)

- `stop_distance = |entry - stop| / entry` (sau các guard đã chỉnh SL trước đó nếu có).
- `risk_dollars = cap * risk_pct`
- `size_usd = min(available_cash, risk_dollars / stop_distance)`  
  (có thể thêm `max_position_usd_cap` cho bucket fast).
- **Ngưỡng duy nhất trong engine:** nếu `size_usd < 25` → **từ chối** (`Position size too small after risk adjustment`).

**Quan trọng:** **25 USD** là sàn nội bộ của RiskEngine, **không** bằng `mr_only_min_trade_usd` (12). Hoàn toàn có thể: risk approve **~25–40 USD**, sau đó dynamic sizing nhân xuống **~2.3 USD** so với floor **12**.

### Bước 2 — Volatility guard

- `size_after_vol`: có thể giảm theo `reduce_size_pct` hoặc block (reject sớm, không tới post-sizing).

### Bước 3 — Dynamic sizing (`apply_dynamic_sizing`, `core/profit/position_sizer.py`)

```
after_dynamic = size_after_vol × confidence_mult × regime_score × strategy_weight × portfolio_heat_mult
```

- **`confidence_mult`**: bậc từ `signal.confidence` + `sizing.confidence_multipliers` (vd. confidence &lt; 0.6 → 0.75).
- **`regime_score`**: mặc định `risk_off → 0.4`, `balanced → 0.85`, `high_momentum → 1.0`; có thể override `regime_scores_by_strategy.mean_reversion.<regime>`.
- **`strategy_weight`**: từ `compute_strategy_weights` (hiệu suất gần đây, có thể &lt; 1).
- **`portfolio_heat_mult`**: từ `compute_allocation_mult` (heat, same regime / same strategy).

### Bước 4 — Combo multiplier

- `final_size_usd *= entry_combo_mult` nếu &lt; 1 (`entry_combo_mult` từ entry edge pipeline).

### Bước 5 — Gán **pre-brain**

- `pre_modifier_usd = final_size_usd` → log **`pre_brain_v4_policy_usd`** (tên lịch sử: “V4 policy” nhưng điểm đo là **trước** `apply_policy_size_breakdown`).

### Bước 6 — Sau pre-brain (chỉ để hiểu vì sao `final` ~ 2.3 vẫn xuất hiện)

- Brain V4: `apply_policy_size_breakdown` → `post_policy_usd`
- Bot edge DEFENSIVE: `× risk_multiplier` (vd. **0.4** trong `config/bot_edge_modes.v1.json`)
- Penalty tier, anti-freeze, under-risk rescale, **tradable clamp** (skip nếu pre &lt; min), notional cap
- **Exchange lot / min notional:** `exchange_qty_preview` — chủ yếu khi post-sizing ≥ internal min nhưng làm tròn qty phá min sàn

**Internal min / MR floor:** `effective_internal_min_trade_usd` — với `single_strategy_mode == mean_reversion` và có `mr_only_min_trade_usd` thì dùng giá trị đó (vd. 12).

---

## 3. Bảng before/after USD từng bước (pre-brain)

Bảng **logic**; số liệu thực lấy từ `sizing_trace` / `sizing_stage_diagnostics` trên từng `entry_rejected`.

| Thứ tự | Bước | Trường log (chính) | Công thức / ghi chú |
|--------|------|-------------------|----------------------|
| 1 | Risk engine | `post_risk_engine_usd` | `min(cash, cap×risk_pct/stop_distance)`; approve cần ≥ **25** |
| 2 | Volatility | `after_volatility_guard_usd` | = `size_after_vol` |
| 3 | × confidence | (trong diagnostics) `after_confidence_size_usd` | `after_vol × confidence_mult` |
| 4 | × regime | `after_regime_size_usd` | × `regime_score` |
| 5 | × strategy weight | `after_strategy_weight_size_usd` | × `strategy_weight` |
| 6 | × portfolio heat | `after_portfolio_heat_size_usd` | × `portfolio_heat_mult` |
| 7 | Dynamic tổng | `after_dynamic_sizing_usd` | khớp `apply_dynamic_sizing` |
| 8 | Combo | `after_combo_rounded_usd` | × `entry_combo_mult` |
| 9 | **Pre-brain** | `pre_brain_v4_policy_usd` | = input Brain V4 |
| — | Ước lượng trần lý thuyết từ risk | `estimate_max_from_risk_usd` | `estimate_max_size_usd_from_risk` (cùng ý tưởng với risk, để soi “đủ tiềm năng không”) |

`build_sizing_stage_diagnostics` trong `sizing_reject_diagnosis.py` mô phỏng **cùng thứ tự nhân** với `apply_dynamic_sizing`.

---

## 4. Vì sao `pre_brain_v4` lại &lt; 12 USD? — xếp hạng nguyên nhân

### 4.1 Nguyên nhân thống kê (thường gặp nhất)

1. **Tích các hệ số dynamic sizing quá thấp** (đặc biệt **DEFENSIVE + `risk_off`**):  
   Ví dụ minh họa: `post_risk = 35` USD (vừa trên 25),  
   `0.75 × 0.4 × 0.6 × 0.8 × 0.4 ≈ 0.058` → **~2.0 USD** pre-brain.  
   Không cần stop “cực rộng” hay lỗi rounding; chỉ cần **risk base vừa đủ 25** và **4–5 nhân &lt; 1**.

2. **`post_risk_engine_usd` chỉ hơi trên 25**  
   Stop **không nhất thiết “quá rộng”** theo nghĩa bất thường — chỉ cần đủ để `risk/stop` ra ~25–30 USD; một khi đó là mức sàn risk engine, **một chuỗi nhân 0.06–0.12** đã đủ đưa xuống ~2–4 USD.

3. **Chênh RiskEngine (25) vs floor MR (12)**  
   Thiết kế cho phép “vùng xám” 25→12 bị **dynamic** nuốt trước khi so với floor 12 tại pre-brain.

### 4.2 Nguyên nhân ít gặp hơn (vẫn kiểm tra)

4. **Volatility guard** giảm mạnh `size_after_vol` so với `post_risk_engine_usd`.  
5. **`strategy_weight` thấp** (lịch sử strategy kém).  
6. **Combo mult &lt; 1** (entry edge).  
7. **Exchange min qty / rounding** — thường manifest **sau** khi đã ≥ internal min; **không** giải thích `pre_brain` &lt; 12.

### 4.3 Những thứ **không** làm giảm `pre_brain`

- **`bot_edge.risk_multiplier` (0.4 DEFENSIVE)** áp **sau** `post_policy_usd`, **không** vào `pre_modifier_usd`.
- **Tradable-floor-clamp** chạy **sau** bot-edge path; **không** sửa pre-brain thấp.

---

## 5. Đề xuất chỉnh **nhỏ nhất** (operator / thiết kế — không auto-apply)

Ưu tiên **đo đúng** rồi mới chỉnh một nút:

1. **Đọc một dòng `entry_rejected` đầy đủ**  
   Kiểm `post_risk_engine_usd`, `after_volatility_guard_usd`, từng bước trong `sizing_stage_diagnostics`, `confidence_mult`, `regime_score`, `strategy_weight`, `portfolio_heat_mult`, `entry_combo_mult`.  
   Xác định **một** nhân nào ăn nhiều nhất (so với 1.0).

2. **Giảm tích hệ số cho MR trong regime xấu (config tay)**  
   - Tăng nhẹ `regime_scores_by_strategy.mean_reversion.risk_off` hoặc global `regime_scores.risk_off` (từ 0.4 lên 0.5–0.55) **chỉ** nếu chấp nhận size lớn hơn trong risk-off.  
   - Hoặc điều chỉnh bucket `confidence_multipliers` cho vùng confidence thấp của MR.

3. **DEFENSIVE `risk_multiplier`** (0.4)  
   Không ảnh hưởng **pre_brain**, nhưng ẟ hưởng **final** sau khi đã qua brain; nếu vấn đề **chỉ** là pre-brain &lt; 12, tăng `risk_multiplier` **không** sửa root pre-brain — vẫn có ích nếu pre-brain ≥ 12 và sau đó tụt.

4. **Early reject / “không đủ pre-brain sau dynamic”** (code tương lai, tùy chọn)  
   Sau `after_combo`, nếu `pre_modifier_usd < eff_min` → reject sớm với `reason_code` rõ (**PRE_BRAIN_BELOW_TRADABLE**) thay vì chạy hết brain + bot-edge — tiết kiệm CPU và log sạch hơn; **không** tăng số lệnh tradable.

5. **Cân nhắc căn chỉnh RiskEngine min (25) với `eff_min`**  
   Rủi ro đổi hành vi toàn hệ thống — chỉ nên làm sau backtest / paper có kiểm soát.

---

## 6. Liên quan chéo: PIPPIN `MR_NO_REVERSAL_CONFIRMATION`

Đây là **gate MR long** (`mr_long_has_reversal_confirmation` + guardrails), **không** thuộc sizing pre-brain. Cooldown hết vẫn có thể fail reversal — độc lập với UAI `pre_brain` / policy squeeze.

---

## 7. File code tham chiếu

| Chủ đề | File |
|--------|------|
| Cycle sizing pipeline | `core/orchestration/cycle.py` |
| Risk base size | `core/risk/engine.py` |
| Dynamic sizing | `core/profit/position_sizer.py` |
| Modifier chain + classifier | `core/risk/sizing_reject_diagnosis.py` |
| Tradable clamp điều kiện | `core/risk/tradable_floor_clamp.py` |
| Bot edge DEFENSIVE mult | `config/bot_edge_modes.v1.json`, `core/profit/bot_edge_controller.py` |
| MR tradability / clamp ngữ cảnh | `docs/v9/mean_reversion_tradability_root_cause.md` |

---

*Tài liệu chẩn đoán: giải thích hành vi hiện tại của code; mọi thay đổi config do operator thực hiện có chủ đích.*
