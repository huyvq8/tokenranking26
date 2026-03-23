# System v10 — Phase 3 (opportunity ranking, advisory)

## Nguyên tắc

- **`phase3_opportunity_ranking.enabled: false`** (mặc định) → không có khối `ranked_opportunities` trong snapshot, `version` vẫn 2 khi có Phase 2.
- **`execution.apply_opportunity_ranking: false`** — cycle / routing **không** đọc ranking trong Phase 3; chỉ observability trên file snapshot + dashboard.

## Cờ

`config/system_v10.v1.json`:

```json
{
  "enabled": true,
  "phase3_opportunity_ranking": {
    "enabled": true,
    "weights": {
      "strategy_score": 0.35,
      "tradability_score": 0.2,
      "execution_readiness_score": 0.2,
      "penalty_tier_score": 0.1,
      "portfolio_fit_score": 0.15
    },
    "top_n_all_strategy": 30,
    "top_n_execution_scope": 20,
    "missed_min_final_score": 0.45,
    "top_n_missed": 15,
    "advisory_portfolio_fit_default": 0.75
  },
  "execution": {
    "apply_opportunity_ranking": false
  }
}
```

Cần **Phase 2** rows market (`market_scored_rows_for_v10` không rỗng): khi `single_mode` bật phải có dual scoring; khi `all` strategy, dùng `scored_rows` đầy đủ.

## Thành phần điểm (advisory)

| Trường | Nguồn |
|--------|--------|
| `strategy_score` | `scores[strategy]` (0–1) từ fit universe |
| `tradability_score` | Margin so với `thresholds[strategy]` + pass_threshold |
| `execution_readiness_score` | 1.0 nếu symbol ∈ `execution_symbols`, else ~0.38 |
| `penalty_tier_score` | Đọc config penalty engine (không có state theo symbol) → điểm advisory cố định |
| `portfolio_fit_score` | `advisory_portfolio_fit_default` (không gọi DB cycle) |
| `final_opportunity_score` | Tổng có trọng số (normalize weights) |

`reason_tags` + `v10_attribution_hints` gắn Phase 1 (nhóm gate) + Phase 2 (market row / execution scope).

## Snapshot

Khi Phase 3 bật: `data/system_v10_scan_snapshot.json` → **`version`: 3**, `scanner.schema_phase`: 3, `scanner.ranked_opportunities`:

- `all_strategy_top`
- `execution_scope_top`
- `missed_due_to_execution_scope` (ứng viên đủ `final` nhưng symbol ∉ `execution_symbols`)

## Ví dụ payload (rút gọn)

```json
{
  "version": 3,
  "scanner": {
    "schema_phase": 3,
    "ranked_opportunities": {
      "schema_phase": 3,
      "weights_effective": {
        "strategy_score": 0.35,
        "tradability_score": 0.2,
        "execution_readiness_score": 0.2,
        "penalty_tier_score": 0.1,
        "portfolio_fit_score": 0.15
      },
      "all_strategy_top": [
        {
          "symbol": "SOL",
          "strategy": "trend_following",
          "strategy_score": 0.72,
          "tradability_score": 0.8125,
          "execution_readiness_score": 0.38,
          "penalty_tier_score": 0.88,
          "portfolio_fit_score": 0.75,
          "final_opportunity_score": 0.5812,
          "reason_tags": [
            "SETUP_VALIDITY_PASS",
            "MARKET_VIEW_PHASE2_ROW",
            "EXECUTION_SCOPE_SYMBOL_MISS",
            "PENALTY_TIER_ADVISORY_NEUTRAL"
          ],
          "v10_attribution_hints": {
            "primary_gate_groups": ["setup_validity", "execution_safety"],
            "strength_axes": ["strategy_score", "tradability_score"],
            "weakness_axes": ["execution_readiness_score"]
          }
        }
      ],
      "execution_scope_top": [],
      "missed_due_to_execution_scope": []
    }
  }
}
```

## Dashboard

System v10 → **Market Scanner**: bảng top all-strategy + missed.  
**Execution Funnel**: top trong execution scope + nhắc đối chiếu `cycle_execution_summary`.

## Tests

`tests/test_system_v10_phase3_ranking.py` — deterministic, phase3 off → bundle rỗng.
