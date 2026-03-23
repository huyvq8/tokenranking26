# Portfolio-aware allocation sau khi MR tradability ổn định

Sau khi nhánh **MR tradability** (mở lệnh tối thiểu, clamp, log, validation, advisory) đã xử lý được “có vào được hay không”, vấn đề tiếp theo là **phân bổ slot và risk budget** khi **nhiều candidate đủ điều kiện cùng lúc**. Tài liệu này khảo sát pipeline hiện tại, đề xuất **lớp allocation mới (ưu tiên advisory)**, câu hỏi báo cáo cần trả lời, file cần chạm khi triển khai, và **rollout advisory → guarded execution**.

---

## 1. Khảo sát pipeline hiện tại

### 1.1 Chọn “candidate cuối cùng” trước khi mở lệnh

**Không có bước ranking toàn portfolio.** Luồng thực tế trong `SimulationCycle.run()` (`core/orchestration/cycle.py`):

1. Lặp **`for symbol, quote in quotes.items():`** — thứ tự phụ thuộc cách build `quotes` (thường theo thứ tự `symbols` truyền vào + `get_quotes_with_fallback`).
2. Với mỗi symbol, lặp **`for strategy in strategies_for_symbol:`** — thứ tự từ `filter_and_order_strategies(...)` (theo regime / `regime_strategy` config) sau khi token intel (nếu bật) giới hạn `allowed_strategies`.
3. `strategy.evaluate(...)` → nếu có `StrategySignal`, chạy **chuỗi gate tuần tự** (bot_edge min score, entry edge pipeline — combo / context gates / entry timing / penalty path, capital bucket, correlation guard, scale-in vs mới, `max_per_symbol`, guardrails, exploration quota, volatility, pre-sizing min, …).
4. **Candidate “thắng”** = **tín hiệu đầu tiên** (theo thứ tự symbol × strategy) **vượt hết gate và qua `RiskEngine`**. Sau khi mở lệnh thành công, inner loop **`break`** — không thử strategy khác trên cùng symbol trong nhánh long/MR đó (sau đó vẫn có nhánh short riêng nếu chưa mở).

**Hệ quả:** Slot concurrent bị chiếm theo **FIFO theo thứ tự duyệt**, không theo **chất lượng kỳ vọng** hay **độ “đủ tradable nhưng mediocre”**.

### 1.2 `max_concurrent_trades` / `max_positions_per_symbol`

| Cơ chế | Vị trí | Ghi chú |
|--------|--------|---------|
| **Concurrent toàn portfolio (và bucket)** | `SimulationCycle._risk_assess_entry` → `RiskEngine.assess` (`core/risk/engine.py`) | `open_positions` / `open_positions_in_scope` so với `max_concurrent_trades` hoặc `max_concurrent_in_scope` (capital split **core/fast**). Bot edge có thể giảm trần qua `bot_edge.max_concurrent_trades` (min với `.env`), truyền `bot_edge_max_concurrent=be_max_conc`. |
| **Hiệu lực tổng hợp** | `core/runtime_effective_snapshot.py` | Dashboard mô tả min(.env, bot_edge). |
| **Per symbol** | `cycle.py` (~dòng 896–903, 1229–1328) | `max_positions_per_symbol` từ `settings`; Binance executor ép tối đa 1/symbol. Thêm lệnh thứ 2 chỉ khi `max_per_symbol >= 2` + zone / different strategy / min distance. |

Áp dụng **sau khi** đã tốn chi phí evaluate + nhiều gate; **không** có lớp “chỉ mở top-K candidate” trước risk.

### 1.3 Sizing theo risk / bot_edge / policy

Thứ tự gần đúng sau khi risk approve (`cycle.py`):

1. **`RiskEngine.assess`** → `size_usd` từ stop distance + risk % (+ override từ profit sizing / profile / fast bucket).
2. **Volatility guard** — có thể giảm size hoặc block.
3. **`compute_allocation_mult`** (`core/profit/allocation_engine.py`) — heat portfolio (`max_portfolio_heat_r`), giảm khi cùng regime / cùng strategy đang mở.
4. **`apply_dynamic_sizing`** — confidence, regime score, **strategy_weight** (`compute_strategy_weights` từ lịch sử).
5. **Combo mult** (entry edge), **brain_v4 `apply_policy_size_breakdown`** (nếu có), **anti-freeze / tradable floor / under-risk rescale**, v.v.

Tức là sizing **điều chỉnh notional** theo chất lượng và tải portfolio một phần, nhưng **không quyết định ai được chiếm slot** khi đã đủ concurrent — candidate đến trước và pass risk sẽ chiếm slot.

### 1.4 Đã có gì liên quan “exploration”

- **`exploration_quota_allows_new_entry`** (`core/portfolio/exploration_quota.py`) — giới hạn concurrent + % notional cho tín hiệu gắn tag exploration (`anti_freeze` config). Đây là **quota riêng**, chưa phải “1 slot luôn dành cho exploration” theo nghĩa ranking toàn portfolio.
- **Strategy mix / weights** — có sẵn trong dynamic sizing; chưa dùng để **sắp xếp thứ tự mở lệnh** cross-symbol.

---

## 2. Đề xuất lớp allocation mới — giai đoạn **advisory**

### 2.1 Mục tiêu

- **Xếp hạng** candidate (chỉ những cái đã hoặc sẽ pass các gate “rẻ” / deterministic) theo trục:
  - **Expected quality**: `quality_score`, `setup_quality`, planned R, signal score, extension, entry_timing outcome, v.v. (đã có slice `_native_signal_log_slice` và path trace).
  - **Tradability / risk-efficiency**: `risk_efficiency_ratio`, có `tradable_floor_clamp_applied` hay không, cờ MR adaptive cooldown — ưu tiên **ít phụ thuộc clamp** khi chất lượng tương đương.
  - **Penalty tier / gate path**: từ penalty engine / `entry_decision_path` nếu đã có structured fields.
  - **Strategy mix**: đếm số slot đang mở theo `strategy_name`; tránh lấp đầy bằng một chiến lược trung bình (ví dụ MR) khi có candidate khác cùng điểm tổng hợp.

**Không** auto-ghi config; phase 1 chỉ **ghi log + báo cáo + dashboard**.

### 2.2 Kiến trúc đề xuất (tách khỏi “ai mở trước” hiện tại)

1. **Shadow / dry candidate list (mỗi cycle hoặc mỗi N phút)**  
   - Thu thập mọi `(symbol, strategy)` có signal sau một mốc gate thống nhất (ví dụ sau `evaluate` + bot_edge score + optional entry edge pipeline **không** mở lệnh).  
   - Gán **allocation_score** (hàm tổng hợp có trọng số, version trong config advisory).

2. **So sánh với thứ tự thực tế**  
   - Log thêm: `would_rank`, `opened_rank`, `skipped_due_to_slot_order`, `better_candidates_deferred` (danh sách rút gọn symbol + score).

3. **Báo cáo 24h/7d** (script + dashboard expander)  
   - Histogram: bao nhiêu lần “top-1 theo score” không được mở vì slot đã đầy bởi candidate xếp hạng thấp hơn.  
   - Gợi ý điều chỉnh **thứ tự duyệt symbol** hoặc bật phase 2 (guarded execution).

### 2.3 Tránh “mediocre nhưng vừa tradable”

Heuristic advisory (có thể đưa vào `allocation_score`):

- Trừ điểm mạnh nếu `tradable_floor_clamp_applied` **hoặc** `risk_efficiency_ratio` dưới ngưỡng (config).
- Trừ điểm nếu penalty path dài / tier cao.
- Cộng điểm nếu strategy đang **underweight** so với target mix (ví dụ target min % slot cho trend vs MR — chỉ advisory cho đến khi có config execution).

---

## 3. Câu hỏi báo cáo cần trả lời

| Câu hỏi | Output advisory đề xuất |
|---------|-------------------------|
| **Chỉ còn N slot, candidate nào nên lấy trước?** | Bảng top-N theo `allocation_score` + lý do ngắn (quality, clamp, penalty, mix). So sánh với thứ tự FIFO thực tế. |
| **Có nên dành 1 slot exploration?** | Metrics: tỷ lệ cycle mà exploration bị `EXPLORATION_QUOTA_FULL` trong khi slot exploitation còn; đề xuất boolean + điều kiện (ví dụ chỉ khi `open_count <= max-1`). Không tự bật. |
| **Có nên giới hạn slot riêng cho mean_reversion?** | Báo cáo: phân bố slot theo strategy 7d; cờ “MR_dominated_cycles”; gợi ý `max_open_mean_reversion` (chỉ trong doc/config mẫu) cho phase execution sau. |

---

## 4. Rollout: advisory → guarded execution

### Phase A — Advisory only (khuyến nghị làm trước)

- Thu thập candidate + score + rank **song song** với luồng hiện tại; **không** đổi thứ tự mở lệnh.
- Ghi `decision_log` event mới (ví dụ `allocation_advisory_ranking`) hoặc field trong `cycle` summary JSON.
- Dashboard + CLI script đọc log / snapshot cycle.

### Phase B — Guarded execution (sau khi có dữ liệu)

- Feature flag: **`portfolio_allocation_ranked_entry.enabled`** (default false).
- Khi bật: **batch đầu cycle** — thu tất cả candidate eligible đến mốc X (trước `RiskEngine`), sort theo score, **lần lượt** gọi risk + execute cho đến khi hết slot hoặc hết candidate (cần refactor để không `break` sớm theo symbol order).
- Guardrails: max 1 thay đổi hành vi / ngày; so sánh PnL và fast-stop rate cohort “ranked vs baseline” (tương tự MR validation).

### Phase C — Chiến lược mix cứng (tuỳ chọn)

- Config `max_concurrent_by_strategy`, `reserved_exploration_slots` — chỉ sau khi Phase B ổn định.

---

## 5. Danh sách file dự kiến cần sửa khi triển khai

| File / nhóm | Vai trò |
|-------------|---------|
| `core/orchestration/cycle.py` | Tách “collect candidates” vs “execute”; tùy flag sort trước risk; cập nhật `open_positions` giữa các lệnh trong cùng cycle nếu ranked batch. |
| `core/profit/allocation_engine.py` hoặc module mới `core/portfolio/allocation_ranking.py` | Hàm `allocation_score(...)`, weights versioned. |
| `core/observability/decision_log.py` / `data/decision_log.jsonl` schema | Event advisory hoặc payload mở rộng. |
| `scripts/report_*.py` + `apps/dashboard/app.py` | Section “Allocation advisory” + top deferred candidates. |
| `config/*.example.json` | Khối `portfolio_allocation_advisory.v1` (enabled, weights, thresholds). |
| `tests/test_*allocation*.py` | Deterministic sort, không mở lệnh khi advisory-only. |

**Không** bắt buộc đụng `RiskEngine` signature trong Phase A; Phase B có thể cần helper “assess without side effects” hoặc lặp lại assess theo thứ tự mới.

---

## 6. Liên kết tài liệu / code liên quan

- Risk concurrent: `core/risk/engine.py`, `cycle.py` (`_risk_assess_entry`).
- Per-symbol: `cycle.py` + `core/config.py` (`max_positions_per_symbol`, zone / add rules).
- Sizing: `core/profit/allocation_engine.py`, dynamic sizing trong `cycle.py`.
- Exploration quota: `core/portfolio/exploration_quota.py`, `config/anti_freeze.v1.json`.
- MR tradability validation / fingerprint: `docs/v9/mr_tradability_config_fingerprint_and_attribution.md` — có thể **join** report allocation theo `fingerprint_hash` để so sánh regime.

---

*Tài liệu thiết kế — không tự động thay đổi hành vi trading; mọi execution mới phải qua flag và review operator.*
