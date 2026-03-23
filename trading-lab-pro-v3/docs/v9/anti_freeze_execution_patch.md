# Anti Freeze Execution Patch (v1)

## Mục tiêu

Patch này hướng dẫn Cursor nâng cấp implementation hiện có từ mức:
- observability tốt
- watchdog có trigger
- edge slope có scaffold
- shadow có recorder

lên mức:
- bot có khả năng tự hồi phục throughput
- không bị kẹt ở trạng thái raw candidates có nhưng signals/opened vẫn bằng 0 quá lâu
- soft fail được chuyển thành reduced execution thay vì chỉ reject
- watchdog có thể nới đa lớp, không chỉ mỗi bot edge

---

# 1. Kết luận implementation hiện tại

## Đã có
- anti-freeze metrics
- runtime override TTL
- no-trade watchdog
- edge slope scaffold
- penalty engine scaffold
- shadow recorder scaffold

## Chưa đủ
- penalty chưa gắn vào decision thực tế
- soft fail chưa map sang action execution
- watchdog mới nới min signal score, chưa nới entry filters
- chưa có exploration execution thật
- edge slope còn phụ thuộc bật tay
- chưa có decay / revert logic đủ rõ cho override

---

# 2. Nguyên tắc patch bắt buộc

## 2.1 Không phá pipeline hiện tại
Mọi thay đổi phải có feature flag trong `config/anti_freeze.v1.json`.

## 2.2 Hard fail thật sự phải ít
Chỉ hard fail nếu thuộc một trong các nhóm:
- data lỗi / stale / thiếu cấu trúc bắt buộc
- exchange / precision / sizing invalid
- kill switch / daily loss / margin / heat breach
- symbol disabled / executor impossible

Các lỗi còn lại nên ưu tiên:
- soft fail
- penalty
- downgrade tier
- delay / shadow / exploration

## 2.3 Không được để watchdog chỉ nới mỗi bot edge
Watchdog phải có khả năng nới đồng thời nhiều lớp soft gate.

## 2.4 Exploration chỉ được chạy khi hard risk vẫn an toàn
Không mở exploration nếu đang vi phạm kill switch, daily stop, margin safety, stale market data.

---

# 3. Config cần thêm / mở rộng

Mở rộng `config/anti_freeze.v1.json` theo hướng sau:

```json
{
  "enabled": true,
  "edge_slope": {
    "enabled": false,
    "auto_enable_on_watchdog": true
  },
  "penalty_tiering": {
    "enabled": true,
    "tier_a_min": 0.60,
    "tier_b_min": 0.50,
    "tier_c_min": 0.40,
    "max_soft_fail_for_reduced": 3
  },
  "watchdog": {
    "enabled": true,
    "window_no_signal_hours": 2,
    "window_no_open_hours": 8,
    "recovery_ttl_minutes": 90,
    "max_stage": 4,
    "decay_check_minutes": 15
  },
  "recovery_actions": {
    "relax_bot_edge": true,
    "relax_entry_filters": true,
    "relax_mr_confirmation": true,
    "allow_soft_fail_upgrade": true,
    "allow_exploration_execution": true
  },
  "exploration": {
    "enabled": true,
    "size_multiplier": 0.20,
    "tp_multiplier": 0.70,
    "sl_multiplier": 0.85,
    "max_concurrent_exploration": 1,
    "top_liquidity_only": true,
    "disable_scale_in": true
  },
  "portfolio_targets_pct": {
    "exploitation": 60,
    "exploration": 15,
    "reserve": 25
  }
}
```

Ghi chú:
- nếu muốn rollout an toàn, giữ `enabled=true` nhưng bật dần từng nhánh con
- `auto_enable_on_watchdog=true` để tránh phải bật edge slope thủ công khi đã xác nhận freeze

---

# 4. Patch SimulationCycle.run

## 4.1 Vấn đề hiện tại
Watchdog đang được gọi sớm, nhưng override mới chỉ ảnh hưởng `effective_min_signal_score()`.
Điều này chưa đủ nếu các gate khác vẫn hard reject.

## 4.2 Mục tiêu patch
Sau khi có bot edge decision + watchdog state, phải tạo một `anti_freeze_runtime_context` dùng xuyên suốt cycle.

## 4.3 Thêm context object
Tạo helper mới, ví dụ:
- `core/observability/anti_freeze_runtime_context.py`

Định nghĩa:

```python
@dataclass
class AntiFreezeRuntimeContext:
    enabled: bool
    watchdog_active: bool
    watchdog_stage: int
    ttl_expires_at: str | None
    auto_edge_slope_active: bool
    relaxed_min_signal_score: float | None
    relax_entry_filters: bool
    relax_mr_confirmation: bool
    allow_soft_fail_upgrade: bool
    allow_exploration_execution: bool
    exploration_size_multiplier: float
    exploration_tp_multiplier: float
    exploration_sl_multiplier: float
    anti_freeze_band: str  # normal | reduced | exploration | shadow_only
```
```

## 4.4 Flow đề xuất trong cycle
Pseudo flow:

```python
bot_edge = compute_bot_edge_decision(...)
watchdog_state = maybe_run_no_trade_watchdog(...)
afr_ctx = build_anti_freeze_runtime_context(
    anti_freeze_config,
    bot_edge,
    watchdog_state,
    runtime_overrides,
)

for symbol in execution_symbols:
    ...
    for candidate in generated_candidates:
        evaluated = evaluate_candidate_with_penalties(candidate, afr_ctx, ...)
        decision = map_candidate_to_execution_action(evaluated, afr_ctx, ...)
        execute_or_record(decision, ...)
```

---

# 5. Patch entry gates: hard → soft + penalty

## 5.1 Vấn đề hiện tại
Các code như:
- ENTRY_WEAK_BODY
- ENTRY_LOW_VOLUME_SPIKE
- ENTRY_FAR_FROM_VWAP
- CANDIDATE_LOW_PLANNED_R
- MR_NO_REVERSAL_CONFIRMATION

nếu vẫn trả reject trực tiếp thì anti-freeze không có ý nghĩa thực chiến.

## 5.2 Quy tắc mới
Mỗi gate phải phân loại severity:
- hard_fail
- soft_fail
- pass

Ví dụ mapping:

### Hard fail
- invalid price data
- size below exchange minimum sau mọi adjustment
- symbol cooldown loại cứng nếu policy bắt buộc
- daily loss stop breached
- margin / leverage / precision invalid

### Soft fail
- body yếu
- volume spike thấp hơn ngưỡng nhẹ
- planned R dưới chuẩn nhưng chưa quá thấp
- VWAP distance hơi xa
- MR reversal chưa đẹp nhưng có oversold mạnh

## 5.3 Data structure đề xuất

```python
@dataclass
class GateResult:
    code: str
    severity: str  # pass | soft_fail | hard_fail
    penalty: float = 0.0
    meta: dict | None = None
```

## 5.4 Hàm tổng hợp gate
Tạo hoặc vá một helper như:
- `evaluate_entry_gates(...) -> list[GateResult]`

Sau đó dùng `accumulate_penalties()` hiện có để tính:
- total_penalty
- hard_fail_count
- soft_fail_codes
- final_score
- suggested_tier

---

# 6. Patch penalty engine vào pipeline thật

## 6.1 Mục tiêu
Biến `penalty_engine.py` từ scaffold thành một phần của decision pipeline.

## 6.2 Công thức khuyến nghị

```python
final_score = max(0.0, candidate_score_raw - total_penalty)
```

## 6.3 Penalty mặc định đề xuất
Chỉ là điểm khởi đầu, phải để config override được:

```python
PENALTY_MAP = {
    "ENTRY_WEAK_BODY": 0.08,
    "ENTRY_LOW_VOLUME_SPIKE": 0.06,
    "ENTRY_FAR_FROM_VWAP": 0.05,
    "CANDIDATE_LOW_PLANNED_R": 0.07,
    "MR_NO_REVERSAL_CONFIRMATION": 0.10,
    "ENTRY_LATE_EXTENSION": 0.06,
}
```

## 6.4 Logic tier
- Tier A: `final_score >= tier_a_min`
- Tier B: `tier_b_min <= final_score < tier_a_min`
- Tier C: `tier_c_min <= final_score < tier_b_min`
- Tier D: `< tier_c_min`

## 6.5 Quy tắc hard fail thắng tuyệt đối
Nếu có `hard_fail_count > 0` → reject ngay, trừ trường hợp code đó được cấu hình downgrade tạm khi watchdog active.

---

# 7. Patch map soft fail → execution action

## 7.1 Vấn đề hiện tại
Có soft fail nhưng chưa sinh hành vi thực tế.

## 7.2 Action mapping bắt buộc

| Điều kiện | Action |
|---|---|
| Tier A, không hard fail | open normal |
| Tier B, không hard fail | open reduced size |
| Tier C, watchdog inactive | shadow hoặc delay |
| Tier C, watchdog active + exploration allowed | open exploration |
| Tier D | reject |
| bất kỳ hard fail | reject |

## 7.3 Helper mới
Tạo helper:
- `map_candidate_to_execution_action(...)`

Output ví dụ:

```python
@dataclass
class ExecutionDecision:
    action: str  # open_normal | open_reduced | open_exploration | shadow | reject | delay
    final_score: float
    tier: str
    size_multiplier: float
    reasons: list[str]
    hard_fail_codes: list[str]
    soft_fail_codes: list[str]
```

---

# 8. Patch exploration execution thật

## 8.1 Vấn đề hiện tại
Shadow recorder chỉ giúp quan sát, chưa tạo trading feedback loop.

## 8.2 Mục tiêu
Cho phép một phần Tier C được nâng thành lệnh thật rất nhỏ khi watchdog đang active.

## 8.3 Điều kiện mở exploration
Chỉ cho phép nếu tất cả đều đúng:
- `afr_ctx.allow_exploration_execution == True`
- không có hard fail
- chưa hit kill switch / daily stop
- không stale market data
- chưa vượt `max_concurrent_exploration`
- symbol nằm trong top liquidity nếu config yêu cầu

## 8.4 Cách chỉnh lệnh exploration
- `size = normal_size * exploration_size_multiplier`
- `tp = normal_tp_distance * tp_multiplier`
- `sl = normal_sl_distance * sl_multiplier`
- `scale_in = disabled`
- `max_hold_hours` ngắn hơn nếu muốn

## 8.5 Audit fields cần ghi
Khi mở exploration, journal / decision log phải có:
- `execution_mode = exploration`
- `anti_freeze_watchdog_stage`
- `anti_freeze_trigger_reason`
- `soft_fail_codes`
- `final_score`
- `tier_before_upgrade = C`

---

# 9. Patch bot edge slope auto-enable

## 9.1 Vấn đề hiện tại
Nếu `edge_slope.enabled = false`, hệ thống vẫn có thể chết vì cliff.

## 9.2 Yêu cầu mới
Khi watchdog kích hoạt recovery từ stage >= 1:
- nếu `edge_slope.auto_enable_on_watchdog = true`
- thì coi như slope active trong TTL hiện tại, dù config gốc đang false

## 9.3 Quy tắc band đề xuất
Ví dụ:
- `>= 0.62` → normal
- `0.56–0.62` → reduced
- `0.50–0.56` → reduced mạnh hơn
- `0.44–0.50` → exploration_only
- `< 0.44` → shadow_only

## 9.4 Tác động band
- `normal`: giữ nguyên
- `reduced`: giảm risk multiplier, cho Tier B mở reduced
- `exploration_only`: chỉ cho Tier C exploration trên top liquidity
- `shadow_only`: không mở lệnh thật, chỉ shadow

---

# 10. Patch watchdog: recovery đa lớp

## 10.1 Vấn đề hiện tại
Watchdog mới nới `relaxed_min_signal_score`, chưa chạm các gate khác.

## 10.2 Recovery ladder đề xuất

### Stage 1
- nới min signal score
- bật edge slope tạm nếu cần

### Stage 2
- nới soft entry filters 5–10%
- body threshold mềm hơn
- volume spike threshold mềm hơn
- planned R minimum mềm hơn

### Stage 3
- MR reversal confirmation chuyển hard reject → soft fail trong phạm vi giới hạn
- cho phép Tier C shadow hoặc delay toàn diện

### Stage 4
- cho phép exploration execution thật ở top liquidity

## 10.3 Runtime override format nên hỗ trợ

```json
{
  "watchdog_stage": 3,
  "relaxed_min_signal_score": 0.51,
  "relax_entry_filters": true,
  "relax_mr_confirmation": true,
  "allow_soft_fail_upgrade": true,
  "allow_exploration_execution": false,
  "expires_at": "2026-03-22T03:00:00Z"
}
```

---

# 11. Patch decay / revert logic

## 11.1 Vấn đề
Nếu chỉ nới mà không revert, bot sẽ drift sang trạng thái quá lỏng.

## 11.2 Yêu cầu
Mỗi override phải có:
- TTL
- stage
- created_at
- expires_at
- decay check interval

## 11.3 Cơ chế decay đề xuất
Mỗi `decay_check_minutes`:
- nếu `signals_fired_count` đã hồi phục ổn định trong N cycle gần nhất
- hoặc đã có `opened_count > 0`
- thì hạ stage xuống dần
- khi stage về 0 thì xóa override

Ví dụ:
- stage 4 → 3 sau 15m nếu đã có signals
- 3 → 2 sau 15m nếu vẫn còn throughput
- 2 → 1 → 0 tương tự

## 11.4 Không revert ngay nếu
- vừa mở exploration nhưng market vẫn nghèo tín hiệu
- đang ở band exploration_only
- số lượng cycle hồi phục chưa đủ mẫu

---

# 12. Patch freeze classification

## 12.1 Mục tiêu
Phân biệt đúng nguyên nhân để watchdog không nới sai chỗ.

## 12.2 Thêm classification

```python
freeze_type = one_of(
    "none",
    "no_market_opportunity",
    "overblocking_policy",
    "bot_edge_cliff",
    "data_issue",
)
```

## 12.3 Heuristic đề xuất
- raw_candidates thấp + low liquidity → `no_market_opportunity`
- raw_candidates cao + hard_block cao → `overblocking_policy`
- raw_candidates cao + bot_edge below cliff → `bot_edge_cliff`
- stale data / API degradation / missing klines → `data_issue`

## 12.4 Chỉ mạnh tay khi
- `freeze_type in {overblocking_policy, bot_edge_cliff}`

---

# 13. Patch metrics và dashboard

## 13.1 Cần thêm vào cycle summary
- `raw_candidates_count`
- `soft_blocked_count`
- `hard_blocked_count`
- `tier_a_count`
- `tier_b_count`
- `tier_c_count`
- `tier_d_count`
- `exploration_opened_count`
- `shadow_recorded_count`
- `freeze_type`
- `watchdog_stage`
- `edge_slope_active_effective`

## 13.2 Dashboard expander nên thêm
- recent watchdog triggers
- current TTL override
- counts theo tier
- ratio raw→tierA/B/C→opened
- exploration vs normal open
- top overblocking codes 24h / 7d

---

# 14. Patch reject learning

## 14.1 Mục tiêu
Học xem gate nào đang chặn quá tay.

## 14.2 Cần ghi cho reject / shadow / exploration
- reason codes
- final score
- tier
- outcome after 15m / 1h / 4h
- regime
- strategy_family

## 14.3 Chỉ số cần tính sau này
- overblocking_score theo code
- protective_value theo code
- missed_opportunity_rate
- exploration_recovery_hit_rate

Hiện tại có thể chỉ cần ghi đủ dữ liệu trước, chưa cần tối ưu model ngay.

---

# 15. File-level implementation gợi ý

## Tạo mới
- `core/observability/anti_freeze_runtime_context.py`
- `core/observability/execution_tiering.py`
- `core/observability/freeze_classifier.py`

## Mở rộng
- `core/observability/no_trade_watchdog.py`
- `core/observability/runtime_override_store.py`
- `core/observability/penalty_engine.py`
- `core/observability/anti_freeze_metrics.py`
- `core/observability/anti_freeze_edge_slope.py`
- `core/observability/shadow_trade_recorder.py`

## Vá luồng chính
- `core/orchestration/cycle.py`
- chỗ evaluate strategy candidates
- chỗ entry gate filtering
- chỗ risk sizing / execution action

## Có thể cần vá thêm
- decision log schema
- journal metadata khi mở exploration
- dashboard tail log / expander anti-freeze

---

# 16. Pseudocode end-to-end

```python
bot_edge = compute_bot_edge_decision(...)
watchdog_state = evaluate_no_trade_watchdog(...)
afr_ctx = build_anti_freeze_runtime_context(bot_edge, watchdog_state, anti_freeze_config)

for symbol in effective_execution_symbols:
    candidates = generate_candidates(symbol, ...)
    raw_candidates_count += len(candidates)

    for candidate in candidates:
        gate_results = evaluate_entry_gates(candidate, afr_ctx, ...)
        penalty_result = accumulate_penalties(candidate.score, gate_results, ...)
        tier = tier_from_final_score(penalty_result.final_score, ...)
        decision = map_candidate_to_execution_action(
            candidate=candidate,
            gate_results=gate_results,
            penalty_result=penalty_result,
            tier=tier,
            afr_ctx=afr_ctx,
            risk_state=risk_state,
        )

        record_anti_freeze_metrics(...)

        if decision.action == "open_normal":
            open_trade(...)
        elif decision.action == "open_reduced":
            open_trade(size_multiplier=decision.size_multiplier, ...)
        elif decision.action == "open_exploration":
            open_trade(
                size_multiplier=afr_ctx.exploration_size_multiplier,
                tp_multiplier=afr_ctx.exploration_tp_multiplier,
                sl_multiplier=afr_ctx.exploration_sl_multiplier,
                execution_mode="exploration",
                disable_scale_in=True,
                ...
            )
        elif decision.action == "shadow":
            record_shadow_trade(...)
        elif decision.action == "delay":
            record_delay(...)
        else:
            record_reject(...)
```

---

# 17. Acceptance criteria cho patch này

## Bắt buộc đạt
1. Khi raw candidates vẫn có trong nhiều cycle, bot không được chỉ vì soft gate mà đưa toàn bộ về reject.
2. Khi watchdog active, phải có khả năng sinh ít nhất một trong ba loại activity:
   - reduced open
   - exploration open
   - shadow record
3. Edge slope có thể được kích hoạt hiệu lực bằng watchdog mà không cần sửa config tay.
4. Entry gates phổ biến như weak body / low volume / low planned R phải có đường đi soft-fail.
5. Override phải tự hết hạn hoặc decay dần khi throughput phục hồi.

## Không được vi phạm
1. Không mở exploration khi hard risk breached.
2. Không bỏ qua exchange minimum / precision / margin constraints.
3. Không ghi đè config repo vĩnh viễn; chỉ dùng runtime TTL overrides.

---

# 18. Thứ tự implement khuyến nghị cho Cursor

## Bước 1
Gắn penalty + gate severity vào cycle, nhưng chưa mở exploration thật.

## Bước 2
Map tier → action: open normal / reduced / shadow / reject.

## Bước 3
Nâng watchdog để nới đa lớp và auto-enable edge slope.

## Bước 4
Bật exploration execution với quota rất nhỏ.

## Bước 5
Thêm decay / revert + freeze classification + dashboard metrics.

---

# 19. Kết luận

Implementation hiện có là nền tốt, nhưng chưa đủ để chống freeze thật sự vì phần reaction còn quá yếu.

Patch này yêu cầu Cursor biến anti-freeze từ hệ thống:
- chỉ quan sát và nới nhẹ

thành hệ thống:
- phân tầng quyết định
- downgrade thay vì reject
- có exploration thật
- tự hồi phục có TTL
- tự co lại khi throughput quay lại

Mục tiêu cuối cùng:
**market còn dữ liệu, risk còn an toàn, bot phải còn hoạt động ở một mức nào đó — không được chết im chỉ vì policy overblocking.**

