# Execution policy — activation path (code order)

This document maps the **actual** call order in Trading Lab Pro v3. It explains why `execution_policy_trace` can stay at **0** while `ENTRY_COOLDOWN` and `PRE_BRAIN_TRADABILITY_GUARD` dominate rejects.

## Call flow (long entry, typical path)

```mermaid
flowchart TD
  A[_apply_entry_edge_pipeline] --> B[resolve_execution_priority_tier]
  B --> C["setattr signal._execution_priority_tier"]
  C --> D[emit_tier_resolved → execution_policy_activation]
  D --> E[Combo / context gates / penalties]
  E --> F[evaluate_entry_timing(... execution_priority_tier=...)]
  F --> G{Cooldown active?}
  G -->|yes| H[try_cooldown_policy_bypass + emit_cooldown_bypass_eval]
  H -->|fail| I[return ENTRY_COOLDOWN + cooldown_bypass_denial_reason]
  H -->|ok| J[details ENTRY_COOLDOWN_bypass]
  G -->|no| K[Confirmation weak body / volume spike]
  K --> L[should_soft_pass_* + emit_soft_pass_eval]
  L -->|fail| M[ENTRY_WEAK_BODY / spike reject]
  L -->|ok| N[execution_policy_soft_pass in details]
  F --> O[Edge pipeline returns ok]
  O --> P[Sizing chain …]
  P --> Q[pre_brain_tradability_guard_check]
  Q -->|fail| R[entry_rejected PRE_BRAIN_TRADABILITY_GUARD + execution_priority_tier]
  Q -->|ok or rescue| S[Open path]
  S --> T[log_decision execution_policy_trace only if soft pass or CD bypass or rescue logged earlier]
```

## Ordering facts (evidence in code)

1. **`_execution_priority_tier`** is resolved at the start of `_apply_entry_edge_pipeline`; **`emit_tier_resolved`** runs **after** entry-context gates pass and **after** ATR/cap **SL/TP adjust**, so `planned_r_multiple` in logs matches what `evaluate_entry_timing` uses for cooldown bypass (`core/orchestration/cycle.py`).
2. **`evaluate_entry_timing`** receives `execution_priority_tier=getattr(signal, "_execution_priority_tier", "normal")` from the same pipeline.
3. **Cooldown bypass** (`try_cooldown_policy_bypass`) runs **inside** `evaluate_entry_timing` when a cooldown blocks entry. It requires `planned_r_multiple_val`; if **None**, meta contains `denial_reason: planned_r_multiple_required_for_bypass` (`core/execution/execution_policy.py`).
4. **`execution_policy_trace`** is **not** emitted on every policy evaluation. It is emitted for:
   - Soft pass / cooldown bypass **success** paths inside timing (see `entry_timing` + `log_decision("execution_policy_trace", …)`).
   - Tradability rescue when `apply_tradability_rescue_decision` succeeds (`core/orchestration/cycle.py`).
   Therefore **failed** bypass / **failed** soft-pass attempts produce **no** `execution_policy_trace`, only `entry_rejected` or `ENTRY_WEAK_BODY` / `ENTRY_COOLDOWN` style outcomes.
5. **`PRE_BRAIN_TRADABILITY_GUARD`** runs **after** the edge pipeline succeeds (`pre_brain_tradability_guard_check` after sizing). It is **not** blocking soft-pass or cooldown bypass earlier; it blocks **after** timing passed. Sizing chain (volatility → risk → dynamic sizing → combo → floor/shrink): see [`pre_brain_sizing_path.md`](./pre_brain_sizing_path.md).

## Diagnostics (no trade behavior change)

- Event: **`execution_policy_activation`** with `phase`:
  `tier_resolved` | `soft_pass_eval` | `cooldown_bypass_eval` | `cooldown_hit` |
  `entry_timing_outcome` | `soft_pass_path`.
- Toggle: `execution_policy.diagnostics.log_activation_events` (default **true** via merged defaults).
- Rollups: `build_execution_funnel_report` → `execution_policy_activation_rollups` + `execution_policy_resolved_config` + **`execution_policy_diagnostic_tables`** (6 bảng chuẩn: tier, CD denied canonical, planned_r None, soft denied canonical, pre_brain by tier, ranked-top).
- Canonical **cooldown bypass denied_by_reason** is aggregated from **`cooldown_bypass_eval`** only (tránh double-count với cùng một lần `entry_rejected` đi kèm).
- Dashboard: Execution funnel — metrics + 6 bảng + config snapshot.

## Interpreting “everything is zero”

| Symptom | Likely meaning |
|--------|----------------|
| `execution_policy_trace_total_n = 0` | No soft pass, no cooldown bypass success, no rescue trace in window — **not** proof that policy is off. |
| `soft_pass_eval.attempted_n = 0` | Confirmation gates never reached weak-body/spike branch (e.g. long-only filters, `apply_to_strategies`, or cooldown returns first). |
| `cooldown_bypass_eval.attempted_n > 0`, `applied_n = 0`, `denied_by_reason` dominated by `planned_r_multiple_required_for_bypass` | `planned_r_multiple` missing at bypass time — see `planned_r_multiple(signal)` / `trade_r_metrics`. |
| `tier_resolved` almost all `normal` | Tier thresholds / advisory match not promoting to `strong` / `top_priority`. |
| `PRE_BRAIN` high with normal tier | Rescue only allows configured tier (default `top_priority`); normal tier fails guard after sizing. |
