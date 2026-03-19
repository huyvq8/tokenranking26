# Checklist hoàn thiện Trading Lab Pro v4

Theo **document/v4** và thứ tự ưu tiên (Phase 1 → 6). Đánh dấu ✅ = đã xong, ⬜ = chưa làm.

---

## Phase 1: Journal Engine — ✅ ĐÃ XONG

| Việc | Trạng thái | Ghi chú |
|------|------------|--------|
| Schema journal: reasons, market_context, risk_score, timeframe, exit_reason, mistake_tags | ✅ | `core/journal/models.py` + migration |
| Context builder (reasons, market_context từ signal + quote) | ✅ | `core/journal/context_builder.py` |
| create_entry nhận context; add_outcome ghi exit_reason, mistake_tags | ✅ | `core/journal/service.py` |
| Cycle gọi build_entry_context và truyền vào create_entry | ✅ | `core/orchestration/cycle.py` |
| Dashboard: Post-Trade Review (10 lệnh, vì sao vào / vì sao thua) | ✅ | Block "Post-Trade Review" trong dashboard |

---

## Phase 2: Reflection Agent — ✅ ĐÃ XONG

| Việc | Trạng thái | Chi tiết |
|------|------------|----------|
| Tạo `core/ai/` với reflection_agent | ✅ | `core/ai/reflection_agent.py` |
| Output JSON: `summary`, `mistakes_found`, `suggested_actions` | ✅ | `prompts/daily_reflection_structured.md` |
| Tích hợp vào ReflectionEngine | ✅ | `out["suggested_actions"]`, `reflection_summary`, `mistakes_found` |
| Script `run_reflection.py` | ✅ | `scripts/run_reflection.py` [--apply-candidate] |

---

## Phase 3: Candidate Config + Promotion Rules — ✅ ĐÃ XONG

| Việc | Trạng thái | Chi tiết |
|------|------------|----------|
| Thư mục `config/` với strategy.active.json, risk.active.json | ✅ | `config/strategy.active.json`, `config/risk.active.json` |
| strategy.candidate.json, promotion_rules.json | ✅ | `config/strategy.candidate.json`, `config/promotion_rules.json` |
| Optimizer agent | ✅ | `core/ai/optimizer_agent.py` — apply_suggested_actions_to_candidate() |
| run_reflection --apply-candidate ghi candidate | ✅ | Script gọi optimizer khi --apply-candidate |

---

## Phase 4: Backtest Validator — ✅ ĐÃ XONG

| Việc | Trạng thái | Chi tiết |
|------|------------|----------|
| Backtest với strategy_config (enabled + disabled_under_regime) | ✅ | `core/backtest/engine.py` + `build_strategy_set_from_config` |
| compare_configs | ✅ | `core/validate/compare_configs.py` — klines_to_dataframe, compare_configs() |
| promotion_rules | ✅ | `core/validate/promotion_rules.py` — check_promotion() |
| Script run_backtest.py | ✅ | `scripts/run_backtest.py` [SYMBOL] |
| Script promote_candidate.py | ✅ | `scripts/promote_candidate.py` [SYMBOL] |

---

## Phase 5: Dashboard Intelligence — ✅ ĐÃ XONG

| Block | Trạng thái | Chi tiết |
|-------|------------|----------|
| 1. Strategy Health | ✅ | Expander "Strategy Health (v4)" — winrate, trades theo strategy |
| 2. Regime Map | ✅ | Expander "Regime Map (v4)" — regime hiện tại + strategy phù hợp |
| 3. AI Reflection Summary | ✅ | suggested_actions hiển thị trong "Phản tư AI" |
| 4. Candidate Config | ✅ | Expander "Candidate Config (v4)" — hiển thị JSON + hướng dẫn run_backtest/promote |
| 5. Blocked Trades | ✅ | core/rejected_signals_log.py; Worker ghi khi bị risk chặn; Expander "Blocked Trades" đọc data/blocked_signals.json |
| 6. Post-Trade Review | ✅ | Đã có (10 lệnh, vì sao vào, exit, mistake_tags) |

---

## Phase 6: Advanced (tùy chọn) — ⬜

| Việc | Trạng thái |
|------|------------|
| Critic Agent (đánh giá chất lượng hệ thống) | ⬜ |
| Multi-agent (Trader / Risk / Critic / Optimizer tách rõ) | ⬜ |

---

## Bốn tiêu chí “thông minh thật” (v4)

| Tiêu chí | Cách đạt | Trạng thái |
|----------|----------|------------|
| Biết vì sao vừa vào lệnh | Journal reasons + market_context + risk_score; dashboard Post-Trade Review | ✅ |
| Biết vì sao vừa thua | Journal exit_reason + mistake_tags; reflection đọc pattern | ✅ (data đủ; AI reflection có thể nâng cấp) |
| Biết nên sửa gì | Reflection → suggested_actions; Optimizer → candidate config | ⬜ Phase 2+3 |
| Biết sửa xong có tốt hơn thật không | Backtest so active vs candidate; promotion rules; promote script | ⬜ Phase 4 |

---

## Thứ tự làm gợi ý

1. **Phase 2** — Reflection Agent output structured (suggested_actions) + prompt + tích hợp ReflectionEngine.
2. **Phase 3** — Tạo config/*.json (active/candidate/promotion_rules), Optimizer ghi candidate từ suggested_actions.
3. **Phase 4** — Backtest theo config, compare_configs, promotion_rules, run_backtest.py, promote_candidate.py.
4. **Phase 5** — Các block dashboard còn thiếu: Strategy Health, Regime Map, AI Reflection (suggested_actions), Candidate Config, Blocked Trades.

Sau khi xong Phase 2–5, v4 coi như hoàn thiện theo doc (trừ Phase 6 tùy chọn).

---

## Kiểm tra tự động

Chạy test v4:

```bash
cd trading-lab-pro-v3
python tests/test_v4_requirements.py
```

Kỳ vọng: `All checks passed (v4 requirements).` (7 test). Chi tiết: `tests/README_V4_VERIFY.md`.
