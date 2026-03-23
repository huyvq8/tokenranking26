# Exit policy refactor (strategy + regime)

## Problem (before)

- TP/SL and break-even / lock-profit behavior were largely **one-size-fits-all**: proactive exit used shared `profit_protection_activation_r`, `move_sl_to_be_after_r`, and TP1/TP2 distances for every strategy.
- **Proactive** `lock_profit_r` trailing could move stop soon after entering profit-protection mode, contributing to **wins that never reach the original TP** (short holds, small realized vs planned reward).
- **Mean reversion** (tight TP, short hold) and **trend following** (wider TP, longer hold) need different exit physics; the old path did not encode that in config.

## Policy (after)

- New file: `config/exit_policy.v1.json`
  - `by_strategy`: TP/SL distances (`atr_or_pct_cap`), BE and lock-profit **R thresholds**, **minimum hold seconds** before BE / lock.
  - `regime_overrides`: shallow adjustments for `high_momentum`, `risk_off`, etc. (merged on top of base strategy policy).
- Code: `core/profit/exit_policy.py`
  - `resolve_exit_policy_for_trade(strategy, regime)`
  - `apply_exit_policy_to_signal_at_entry` — sets `signal.stop_loss` / `take_profit` and `_exit_policy_snapshot` for KPI.
  - `evaluate_exit_policy_move_sl` — BE / lock-profit **only** when `unrealized_r` and `hold_seconds` gates both pass.

**Default:** `enabled: false` in `exit_policy.v1.json` for **backward compatibility**. Set `"enabled": true` when ready to roll out.

## Integration points

1. **Entry (before `open_position`)** — `_apply_exit_policy_v1_before_open` in `core/orchestration/cycle.py` (main path + smart-short path).
2. **Position review** — block **1b** runs **before** proactive exit; proactive **lock-profit trailing** MOVE_SL is **skipped** when `supersede_proactive_lock_profit_trailing` is true (merged into `pe_cfg` as `exit_policy_v1_supersedes_trailing`).
3. **Observability**
   - Open: `execution_kpi_json` includes `exit_policy` snapshot (`tp_pct_at_entry`, `sl_pct_at_entry`, triggers, …) via `execution_kpi_dict_from_signal`.
   - Move SL: `decision_log` event `move_sl` with `move_sl_reason`, `move_sl_trigger_r`, `hold_seconds_at_move`, `exit_policy_version`.
   - Close: `merge_exit_outcome_into_close_kpi` adds `exit_reason_detail`, `realized_pct_at_close`.

## Expected KPI impact

- **Higher expectancy** (not just win rate): fewer premature SL tightens; TP distances aligned with strategy.
- **Fewer “green but not TP”** exits driven by generic trailing — replaced by explicit BE/lock rules and hold gates.
- Measurement: `scripts/report_exit_policy_effectiveness.py` over closed trades with populated KPI JSON.

## Rollout checklist

1. Back up DB / config.
2. Set `"enabled": true` in `exit_policy.v1.json`.
3. Monitor `move_sl` reasons (`break_even` vs `lock_profit`) and close `exit_reason_detail` distribution.
4. Tune `be_trigger_r` / `min_hold_seconds_before_be` per strategy if still too early.
