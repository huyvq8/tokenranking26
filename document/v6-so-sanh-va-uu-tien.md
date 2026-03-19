# So sánh dự án hiện tại với v6 — Tư vấn có hợp lý không & Ưu tiên thực hiện

## 1. So sánh nhanh: Hiện tại vs v6

| Thành phần v6 | Dự án hiện tại | Khoảng trống |
|---------------|-----------------|--------------|
| **Dynamic position sizing** | Size = min(cash, `risk_dollars / stop_distance`); `risk_dollars = capital × default_risk_pct` (cố định) | Không có confidence mult, strategy weight, regime score, volatility mult, portfolio heat. |
| **Strategy weighting** | Mọi strategy dùng chung logic risk; có `strategy_accuracy` (win rate) nhưng không dùng để điều chỉnh size. | Chưa có weight theo PF/drawdown/rolling performance. |
| **Volatility guard** | Chỉ có regime (high_momentum / risk_off / balanced); không có ATR/volume/distance MA. | Thiếu block/reduce khi volatility cao (đã nêu trong check-audit). |
| **Regime score** | Regime là nhãn (on/off); không có điểm 0.3–1.2. | Chưa có regime score để nhân vào size. |
| **Allocation / portfolio heat** | `max_concurrent_trades`, `max_positions_per_symbol`; không có “heat” R hay concentration. | Chưa có portfolio heat mult, same-regime/same-strategy reduce. |
| **Expectancy engine** | Có `strategy_accuracy`, `learned_from_history`; chưa có expectancy R theo (strategy, regime, side). | Chưa có expectancy map để feed weight/block. |
| **Profit layer orchestrator** | Flow: signal → risk.assess → size cố định. | Chưa có bước: volatility guard → regime score → strategy weight → allocation → position sizer. |
| **Optimizer action types** | Chỉ `disable_strategy`, `disable_strategy_under_regime`. | Thiếu: increase_min_confidence, reduce_risk_per_trade, SL/TP ATR, reduce_weight_under_regime. |
| **Config profit** | Chỉ strategy.active/candidate, risk qua settings. | Chưa có profit.active.json / profit.candidate.json. |
| **Dashboard profit** | Có strategy health, reflection, blocked trades. | Chưa có: Profit Layer Decision, Strategy Allocation Table, Volatility Guard, Portfolio Heat, Expectancy Map. |

**Kết luận so sánh:** v6 bổ sung đúng chỗ dự án đang thiếu: “vào bao nhiêu”, “strategy đáng bao nhiêu vốn”, “volatility có nên giảm size”, “khi nào trade ít hơn”. Kiến trúc v6 (profit layer tách, config profit, phase 1→5) phù hợp với codebase hiện tại (risk engine, cycle, Binance sync đã ổn).

---

## 2. Tư vấn v6 có hợp lý với dự án này không?

**Có, hợp lý**, vì:

1. **Không đòi viết lại toàn bộ** — Thêm lớp “profit” trước/sau risk, giữ nguyên cycle, journal, reflection, sync Binance.
2. **Bù đúng điểm yếu đã audit** — Volatility guard, strategy weight, sizing động là những mục đã ghi “thiếu” hoặc “chưa đủ” trong check-audit.
3. **Tận dụng sẵn có** — Có ATR (sl_tp_update), klines, quote (volume, change_24h), strategy_accuracy, learned_from_history; có thể tái dùng cho volatility guard, regime score, strategy weight, expectancy.
4. **Tách config active/candidate** — Giữ cách làm hiện tại, chỉ thêm profit.active / profit.candidate và promotion rules cho profit.
5. **Phase rõ ràng** — Làm từng bước: guard → sizing → weight/expectancy → optimizer actions → dashboard, giảm rủi ro và dễ rollback.

**Lưu ý:**  
- Regime hiện tại chỉ 3 nhãn (high_momentum, risk_off, balanced); v6 nói trend_high_momentum, clean_pullback, range_chop, panic_dump — có thể map từ 3 nhãn sang score trước, sau mới mở rộng regime nếu cần.  
- MA25/MA99 cho volatility guard cần thêm dữ liệu (hiện có 1h/5m/4h); có thể làm bước đầu chỉ với ATR + volume ratio.

---

## 3. Ưu tiên cần thực hiện (theo v6 + phù hợp dự án)

Thứ tự dưới đây bám phase v6, đi từ nền tảng an toàn (guard, sizing) rồi mới tới tối ưu vốn (weight, expectancy) và điều khiển mềm (optimizer, dashboard).

### Ưu tiên 1 — Volatility guard (Phase 1 v6)

- **Mục tiêu:** Chặn hoặc giảm size khi volatility quá cao / panic, tránh bị “giết” bởi biến động.
- **Lý do ưu tiên:** Đã xác định thiếu trong check-audit; ít đụng core; log rõ (block_reason, reduce_size_pct).
- **Việc cụ thể:**
  - Thêm `core/profit/volatility_guard.py` (hoặc `core/risk/volatility_guard.py`): input ATR, volume ratio, (tuỳ chọn) distance MA; output `allow_trade`, `reduce_size_pct`, `block_reason`.
  - Dùng ATR từ nến 1h (đã có trong sl_tp_update); volume từ quote hoặc nến.
  - Trong cycle: sau risk.assess pass, gọi volatility guard; nếu block thì không mở lệnh và log (rejected / blocked_by_volatility_guard); nếu reduce thì nhân size với (1 - reduce_size_pct).
  - Log mọi quyết định (blocked / reduced) để dashboard và debug.
- **Đầu ra:** Có thể chặn trade khi ATR quá cao; giảm size khi volume spike; có log và lý do.

---

### Ưu tiên 2 — Dynamic position sizing (Phase 2 v6)

- **Mục tiêu:** Bỏ fixed size; size = base_risk × confidence_mult × (strategy_weight, regime_score, volatility_mult, portfolio_heat_mult).
- **Lý do ưu tiên:** Ảnh hưởng trực tiếp đến PnL và drawdown; công thức v6 rõ ràng, dễ gắn vào RiskEngine hoặc layer mới.
- **Việc cụ thể:**
  - Thêm `core/profit/position_sizer.py` (hoặc mở rộng risk.engine): đầu vào signal, portfolio_state, metrics, config; đầu ra `final_risk_usd`, `position_size_usd`, và các multiplier (để log).
  - Confidence multiplier: map signal.confidence (0.55–0.72) sang mult (vd. 0.75 / 1.0 / 1.2) theo config.
  - Regime score: map regime hiện tại (high_momentum / risk_off / balanced) sang 0.3–1.0 (hoặc 0.3–1.15 như v6).
  - Strategy weight & portfolio heat: giai đoạn đầu có thể cố định 1.0; Phase 3 sẽ thay bằng engine thật.
  - Tích hợp: cycle gọi position sizer thay vì (hoặc sau) risk.assess; nếu giữ risk.assess thì sizer dùng output của risk (approved, base size) rồi nhân thêm các mult.
  - Config: thêm `config/profit.active.json` (base_risk_pct, confidence_multipliers, regime_scores).
- **Đầu ra:** Size thay đổi theo confidence và regime; vẫn tương thích Binance và reconciliation.

---

### Ưu tiên 3 — Strategy weight + Expectancy engine (Phase 3 v6)

- **Mục tiêu:** Không chia vốn đều mọi strategy; dồn vốn vào combo (strategy/regime/side) đang có edge.
- **Lý do ưu tiên:** Cần có số liệu (weight, expectancy) thì dynamic sizing và optimizer mới “có gì để điều chỉnh”.
- **Việc cụ thể:**
  - **Expectancy engine:** Đọc lệnh đóng (Trade + Journal/regime); tính expectancy R (và nếu cần WinRate×AvgWin - LossRate×AvgLoss) theo (strategy, regime, side); output map strategy/regime → expectancy_r, sample, quality. Dùng lại `learn_from_history` / `compute_metrics` theo strategy.
  - **Strategy weight engine:** Từ PF, win rate, drawdown (rolling 20–30 lệnh) tính weight 0.25–1.5; config min/max, lookback, min_sample.
  - Nối vào position sizer: strategy_weight và (sau này) regime_score lấy từ expectancy/weight.
  - Log và (sau này) dashboard: strategy | weight | expectancy | PF | DD | sample.
- **Đầu ra:** Có strategy weight và expectancy map; sizing có thể nhân theo weight; optimizer có thể dùng expectancy để suggest reduce_weight_under_regime.

---

### Ưu tiên 4 — Optimizer action types mới (Phase 4 v6)

- **Mục tiêu:** AI không chỉ “tắt strategy” mà còn “trade ít hơn / nhỏ hơn / đòi confidence cao hơn / đổi SL-TP”.
- **Lý do ưu tiên:** Reflection đã có suggested_actions; thiếu action type là đã nêu trong check-audit.
- **Việc cụ thể:**
  - Trong `core/ai/optimizer_agent.py` (và reflection agent nếu có): hỗ trợ thêm type: `increase_min_confidence`, `reduce_risk_per_trade`, `increase_sl_atr_multiplier`, `decrease_tp_rr`, `reduce_weight_under_regime`.
  - Lưu vào candidate: strategy.params hoặc profit.candidate (min_confidence, risk_pct, sl_atr_mult, tp_rr, weight_under_regime).
  - Áp dụng khi build strategy / risk / profit config: đọc candidate và override (vd. min_confidence cho strategy X, base_risk_pct cho strategy Y).
- **Đầu ra:** Optimizer sinh được “trade nhỏ hơn”, “đòi confidence cao hơn”, “giảm weight under regime”; promotion vẫn qua backtest/validation, không sửa active trực tiếp.

---

### Ưu tiên 5 — Dashboard profit panels (Phase 5 v6)

- **Mục tiêu:** Nhìn được “hệ thống kiếm tiền bằng cách nào”: từng quyết định profit layer, allocation, volatility, expectancy.
- **Lý do ưu tiên:** Cần sau khi đã có dữ liệu từ Phase 1–4 (guard, sizing, weight, expectancy).
- **Việc cụ thể:**
  - **A. Profit Layer Decision** — Cho tín hiệu gần nhất (hoặc last N): confidence_mult, strategy_weight, regime_score, volatility_mult, final size; có thể trong block “Tín hiệu” hoặc block riêng.
  - **B. Strategy Allocation Table** — Bảng Strategy | Weight | Expectancy | PF | DD | Sample từ expectancy + strategy weight.
  - **C. Volatility Guard** — Số lần blocked / reduced; top symbol theo ATR spike (nếu lưu).
  - **D. Portfolio Heat** — Current heat (R), heat by regime/strategy (khi allocation engine đã có).
  - **E. Expectancy Map** — Bảng strategy × regime, màu theo expectancy (xanh/đỏ).
- **Đầu ra:** Dashboard phản ánh đủ profit layer và giúp debug/tối ưu.

---

### Ưu tiên 6 — Allocation engine + Portfolio heat (bổ sung Phase 3)

- **Mục tiêu:** Giới hạn “nhiệt” danh mục (max R chưa chốt); giảm size khi nhiều lệnh cùng regime/strategy.
- **Lý do ưu tiên:** v6 coi đây là phần của công thức sizing; có thể làm đơn giản trước (heat = tổng risk_usd chưa chốt quy về R; mult theo số lệnh cùng regime/strategy).
- **Việc cụ thể:**
  - `core/profit/allocation_engine.py`: input open positions, config max_portfolio_heat_r; output portfolio_heat_mult, reason.
  - Rule đơn giản: nếu tổng risk (theo R) > max → mult < 1; nếu 2+ lệnh cùng regime hoặc cùng strategy → mult giảm (vd. 0.75, 0.8).
  - Nối vào position sizer như v6.
- **Đầu ra:** Có portfolio heat mult; sizing và dashboard (heat panel) dùng được.

---

## 4. Bảng ưu tiên tóm tắt

| Thứ tự | Hạng mục | Phase v6 | Mục tiêu | Phụ thuộc |
|--------|----------|----------|----------|-----------|
| 1 | Volatility guard | 1 | Chặn/reduce khi volatility cao | ATR, volume (đã có hoặc dễ lấy) |
| 2 | Dynamic position sizing | 2 | Size theo confidence + regime (+ sau này weight/heat) | Config profit.active (base_risk_pct, confidence_mult, regime_scores) |
| 3 | Strategy weight + Expectancy engine | 3 | Weight theo PF/DD; expectancy theo strategy/regime | Trade history, strategy_accuracy đã có |
| 4 | Optimizer action types mới | 4 | increase_min_confidence, reduce_risk_per_trade, … | Candidate config, reflection suggested_actions |
| 5 | Dashboard profit panels | 5 | Hiển thị quyết định profit, allocation, vol, expectancy | Phase 1–4 đã có dữ liệu |
| 6 | Allocation engine / portfolio heat | 3 | Portfolio heat mult, same-regime/strategy reduce | Open positions, risk_usd per position |

---

## 5. Kết luận

- **Tư vấn v6 hợp lý với dự án hiện tại:** Bù đúng chỗ thiếu (volatility, sizing động, strategy weight, expectancy, optimizer actions), không phá kiến trúc sẵn có, và tận dụng dữ liệu/logger hiện tại.
- **Ưu tiên thực hiện đề xuất:**  
  1) Volatility guard → 2) Dynamic sizing (confidence + regime, sau đó thêm weight/heat) → 3) Strategy weight + Expectancy (+ allocation/heat) → 4) Optimizer action types → 5) Dashboard profit panels.  
  Làm đúng thứ tự này giúp dự án tiến từ “có nên vào” sang “vào bao nhiêu, strategy nào đáng vốn, khi nào trade ít hơn” mà vẫn giữ tương thích Binance và flow hiện tại.
