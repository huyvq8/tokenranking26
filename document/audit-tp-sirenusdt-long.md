# Audit: Take-Profit logic — SIRENUSDT LONG

**Position:** SIRENUSDT LONG  
**Entry:** 0.8584 | **Current price:** 0.8986 | **Current TP:** 1.0050 | **Current SL:** 0.8584  
**Timeframe:** 1h

---

## 1. How TP was calculated

### 1.1 At signal (open) time

TP **at entry** comes from the **strategy that fired**; there is no ATR or resistance in the initial formula.

**Current code** (`core/strategies/implementations.py`):

| Strategy (long) | TP formula | TP % from entry |
|-----------------|------------|------------------|
| trend_following | `price × 1.06` | +6% |
| breakout_momentum | `price × 1.05` | +5% |
| mean_reversion | `price × 1.04` | +4% |

So **at open**, TP would have been one of: **0.9099** (6%), **0.9013** (5%), or **0.8927** (4%) if entry was 0.8584.

### 1.2 Why current TP is 1.0050

**Current TP = 1.0050** is **+17.1%** above entry (0.8584). That is **above any built-in long strategy’s TP** (4–6%), so one of these happened:

1. **TP was raised later** by `suggest_sl_tp_update` (e.g. on `big_body_bull`):  
   `candidate_tp = entry + extra + (current_tp - entry) * 0.3` and then capped by:
   - ATR: `TP ≤ entry + 2.5 × ATR(14)`
   - Structure: `TP ≤ recent_high × 1.01`
   - Learned: `TP ≤ entry × (1 + learned_max_tp_pct)`
2. **Caps were loose** at the time (e.g. high recent high or large ATR), so the raised TP stayed at 1.0050.
3. Or a **custom/other** logic set TP (e.g. manual or different code path).

**Conclusion:** TP was **not** computed by a single formula; it started from a **fixed % per strategy (4–6%)** and was **likely increased later** by the rule-based updater, with caps that allowed up to ~17%.

---

## 2. Realized risk–reward ratio (from entry / SL / TP)

- **Entry:** 0.8584  
- **Current SL:** 0.8584 (breakeven)  
- **Current TP:** 1.0050  

**Risk (at open):**  
If the **original** SL was strategy-typical (e.g. −3%):  
`risk = 0.8584 × 0.03 = 0.02575`  

**Reward (to current TP):**  
`reward = 1.0050 − 0.8584 = 0.1466`  

**Planned R:R (at open, assuming 3% risk):**  
`RR = reward / risk = 0.1466 / 0.02575 ≈ 5.69`  

**Now (SL at entry):**  
- Realized risk from entry = 0 (breakeven).  
- Reward to TP unchanged ⇒ **effective RR from here** is “infinite” (no risk), but **distance to TP** = 17.1% from entry (11.8% from current price 0.8986).

So: **realized RR from entry** = **~5.69** (if we use initial 3% risk). That is very high and makes the trade highly sensitive to “will price reach +17%”.

---

## 3. Is TP too far? (ATR, resistance, historical move)

### 3.1 vs ATR (1h)

- **Code rule** (`sl_tp_update.rule_based_suggest`): TP is capped at `entry + 2.5 × ATR(14)` (1h).
- **TP distance from entry:** 0.1466 (17.1%).
- So for the cap **not** to have cut TP down, we need:  
  `2.5 × ATR(14) ≥ 0.1466` ⇒ **ATR(14) ≥ 0.0586** (about 6.8% of entry).  
- If 1h ATR was **smaller** (e.g. 2–4% of price), then 2.5×ATR would be 5–10% and the **TP at 17.1% would have been above the ATR cap** ⇒ then either the cap was not applied for this update, or ATR was unusually large at that moment.

**Verdict:** Without the actual 1h ATR at the time of the TP update we cannot be sure; but **if ATR(14) is below ~6.8% of price**, this TP is **too far** relative to the intended ATR cap.

### 3.2 vs nearest resistance

- **Code:** When adjusting TP (big_body_bull), TP is capped at `recent_high × 1.01` (recent high = max high of last 10 candles).
- So **if** the updater ran correctly, TP = 1.0050 implies that at that time **recent_high** was at least about **0.995** (1.0050 / 1.01). So the system treated “resistance” as at least there.
- For **current** market: we don’t have live 1h highs here. You should check: **nearest resistance above 0.8986** (e.g. from recent swing highs or order book). If resistance is **below 1.0050** (e.g. 0.92–0.95), then TP is **above** that resistance and may be **too optimistic**.

**Verdict:** TP is **potentially too far** if the nearest meaningful resistance is well below 1.0050; need chart/context to confirm.

### 3.3 vs historical move size of this strategy

- **Strategies’ built-in TP:** 4–6% for longs. So “normal” for the system is **4–6%**, not 17%.
- **tp_reach_analysis** (and learned_max_tp_pct) shows that many longs close in profit **below** TP (SL moved up, proactive, etc.); average actual profit % is often **below** the set TP%. So a **17% TP** is **well above** both:
  - the strategy design (4–6%), and  
  - typical “historical move” the system actually captures.

**Verdict:** TP at 17.1% is **too far** relative to the strategy’s historical move size (and design).

---

## 4. Verdict on this TP

| Criteria | Result |
|----------|--------|
| ATR (1h) | Unclear without ATR; if ATR &lt; ~6.8% of price, TP is too far. |
| Resistance | Possibly too far if resistance is below 1.0050. |
| Historical move / strategy | Too far (strategy uses 4–6%; 17% is 3× that). |

**Conclusion:** This TP is **too optimistic** and **partially logically incorrect** for the current system:

- **Too optimistic:** 17% is far above the 4–6% the strategies are designed for and above what the system usually realizes.
- **Logically inconsistent:** SL was correctly moved to breakeven, but TP was left (or raised) to a level that the system’s own rules (ATR/structure cap) might have limited if applied strictly; and it no longer matches a “realistic” first target for this strategy.

---

## 5. Smarter exit model (TP1, TP2, trailing, proactive)

### 5.1 Proposed structure

- **TP1 (first target):** e.g. **1.5–2R** or **4–6%** from entry (aligned with strategy).  
  - Example: entry 0.8584, 2R with initial risk 3% ⇒ ~6% ⇒ **TP1 ≈ 0.910**.
- **TP2 (extension):** only if TP1 is hit and structure/trend still valid; e.g. **3R or 8–10%** from entry, or **recent_high × 1.01** (current code cap).  
  - Example: **TP2 ≈ 0.944–0.95** (or use recent_high × 1.01 from 1h).
- **Trailing stop:** after TP1 (or after e.g. 1.5R unrealized), switch to trailing (e.g. ATR-based or % callback) instead of a fixed TP2, to capture extension without a single far level.
- **Proactive exit:** when **reversal is confirmed** (e.g. exit score from `proactive_exit_engine`: close below EMA, break of swing low, bearish engulfing, etc.) close the remainder even if TP2 not hit.

### 5.2 For this position specifically (current price 0.8986)

- **Unrealized:** ~+4.7% from entry. SL already at 0.8584 (breakeven).
- **Sensible next steps:**
  - **TP1:** e.g. **0.910** (≈6% from entry) — near current strategy design; consider closing part there.
  - **TP2:** e.g. **0.944** (≈10%) or **recent_high × 1.01** — only if you keep a runner.
  - **Trailing:** e.g. trail from 0.8986 with callback 1–1.5% (or 0.5× ATR) so you don’t need to guess 1.0050.
  - **Proactive exit:** enable logic that closes on confirmed reversal (e.g. from `proactive_exit_engine` / casecheck) instead of holding to 1.0050.

This gives a **multi-tier TP + trailing + proactive exit** as requested.

---

## 6. Explanation field for dashboard (implementation)

So that the dashboard can show **why TP was chosen**, the following was added:

- **Journal:** New optional field **`tp_sl_explanation`** (Text) on `JournalEntry` (`core/journal/models.py`).
- **Build:** `build_tp_sl_explanation(signal)` in `core/journal/context_builder.py` — builds a short line: strategy name, SL % from entry, TP % from entry, planned R:R.
- **At entry:** `JournalService.create_entry(..., tp_sl_explanation=...)`; if not passed, it uses `build_tp_sl_explanation(signal)` so every new journal entry gets an explanation.
- **Dashboard:** Post-Trade Review table has a column **"TP/SL lý do"** showing `tp_sl_explanation` for each journal entry (`apps/dashboard/app.py`).

**DB migration:** If the DB already exists, add the column (e.g. SQLite: `ALTER TABLE journal_entries ADD COLUMN tp_sl_explanation TEXT;`). New DBs created with `Base.metadata.create_all()` will include the column.

---

## Summary table

| Item | Value / conclusion |
|------|--------------------|
| How TP was set | Strategy fixed % (4–6%) at open; later likely raised by rule (big_body_bull) with ATR/structure cap; cap may have been loose ⇒ 17%. |
| Realized RR (from entry) | ~5.69 (assuming initial 3% risk). |
| TP vs ATR | Possibly too far if 1h ATR &lt; ~6.8% of price. |
| TP vs resistance | Possibly too far if resistance &lt; 1.0050. |
| TP vs strategy history | Too far (17% vs 4–6% design and typical realized move). |
| Verdict | **Too optimistic**; partially **logically inconsistent** with strategy and caps. |
| Better model | **TP1** (e.g. 6%), **TP2** (e.g. 10% or recent_high×1.01), **trailing** after TP1, **proactive exit** on confirmed reversal. |

---

## 7. Case này đã có phương án tốt nhất chưa?

**Chưa đủ.** Phương án tốt nhất đã được **đề xuất** (mục 5) và **một phần đã triển khai**; phần còn lại **chưa có trong code**.

### Đã có (triển khai)

| Hạng mục | Trạng thái |
|----------|------------|
| **Audit đầy đủ** (cách tính TP, RR, so ATR/kháng cự/lịch sử, verdict) | ✅ Trong tài liệu này. |
| **Đề xuất mô hình thoát** (TP1, TP2, trailing, proactive exit) | ✅ Mục 5 + con số cụ thể cho vị thế (TP1 ≈ 0.910, TP2 ≈ 0.944, v.v.). |
| **Explanation field “why TP was chosen”** | ✅ `JournalEntry.tp_sl_explanation`, `build_tp_sl_explanation(signal)`, cột “TP/SL lý do” trên dashboard; migration DB đã có. |

### Chưa có (chưa triển khai trong code)

| Hạng mục | Trạng thái |
|----------|------------|
| **TP1 / TP2** (chốt một phần tại TP1, runner tại TP2) | ❌ Chưa có logic partial close theo TP1/TP2; execution chỉ có TP/SL cố định (hoặc Binance trailing). |
| **Trailing “trong app”** (sau TP1 hoặc theo ATR/callback trong code) | ❌ Chỉ có tùy chọn Binance trailing (callback %), không có trailing nội bộ theo TP1/ATR. |
| **Proactive exit** (profit protection mode + reversal score) | ❌ Module `proactive_exit_engine` chưa có; casecheck / `proactive-exit-engine-tasks.md` mới là spec. |

### Kết luận

- **Trên giấy:** Phương án tốt nhất cho case này đã rõ: TP1 ≈ 0.910, TP2 ≈ 0.944 (hoặc recent_high×1.01), trailing sau TP1, thoát chủ động khi đảo chiều xác nhận.
- **Trong code:** Mới có **giải thích TP/SL** (journal + dashboard). **Chưa có** TP nhiều tầng, trailing trong app, hay proactive exit.
- **Để “case này có phương án tốt nhất” đầy đủ:** Cần triển khai theo `document/proactive-exit-engine-tasks.md` (proactive exit + profit protection) và thêm logic TP1/TP2 + partial close (và/hoặc trailing trong app) rồi áp dụng cho các lệnh tương tự.
