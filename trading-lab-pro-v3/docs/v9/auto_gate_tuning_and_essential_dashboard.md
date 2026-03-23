# Auto Gate Tuning & Essential Dashboard (v1)

## Mục tiêu

Xây một hệ thống tự động:
- phát hiện gate nào đang chặn quá tay
- tự đề xuất hoặc tự áp dụng nới gate có kiểm soát
- chỉ hiển thị các thông tin thật sự cần xem để vận hành
- bỏ qua log raw, noise, và các bảng ít giá trị quyết định

Hệ thống này không thay thế risk hard-stop. Nó chỉ tối ưu các soft gate / threshold / penalty để bot không bị overblocking.

---

# 1. Triết lý vận hành

## Không tối ưu theo cảm giác
Mọi tuning phải dựa trên 3 nhóm tín hiệu:
- throughput: bot có đang bị nghẽn không
- quality: lệnh mở ra có đang xấu đi không
- opportunity cost: gate có đang bỏ lỡ kèo tốt không

## Không auto sửa gate hard-risk
Tuyệt đối không auto tune các gate sau:
- kill switch / daily stop
- exchange minimum / precision
- margin / leverage invalid
- stale / missing data
- cooldown hard
- structure break hard

## Chỉ auto tune các soft gate
Ví dụ:
- ENTRY_WEAK_BODY
- ENTRY_LOW_VOLUME_SPIKE
- ENTRY_FAR_FROM_VWAP
- ENTRY_LATE_EXTENSION
- CANDIDATE_LOW_PLANNED_R
- các CONTEXT_GATE_* loại mềm

---

# 2. Kiến trúc tổng thể

## Module mới

### A. gate_tuning_registry.py
Định nghĩa các gate được phép auto tune:
- gate_code
- current_mode
- min/max penalty
- min/max threshold
- allowed_actions
- cooldown_between_adjustments
- rollback_policy

### B. gate_impact_analyzer.py
Tính impact của từng gate từ decision logs / shadow outcomes / opened trades:
- block rate
- soft fail rate
- open-after-soft rate
- missed opportunity score
- protective value
- fast-stopout contribution
- pnl contribution

### C. gate_tuning_engine.py
Sinh tuning proposals hoặc auto-apply runtime overrides có TTL:
- hard -> soft (chỉ nếu gate nằm trong allowlist)
- penalty tăng/giảm
- threshold nới/chặt
- regime-specific threshold override

### D. gate_tuning_store.py
Lưu proposal / applied tuning:
- created_at
- gate_code
- previous_value
- proposed_value
- reason
- expires_at
- outcome_after_ttl
- rollback_status

### E. essential_ops_dashboard.py
Chỉ render các khối thông tin thật sự cần quyết định.

---

# 3. Dữ liệu đầu vào bắt buộc

Hệ thống auto tuning chỉ dùng các dữ liệu sau:
- cycle_execution_summary
- entry_rejected
- entry_gate_soft_fail
- entry_opened
- shadow_outcome
- closed trade outcomes
- penalty_tier_at_entry
- anti_freeze metrics

Không kéo full raw log lên UI.

---

# 4. Mô hình chấm điểm gate

Mỗi gate được tính 1 score tổng hợp theo cửa sổ 24h / 7d.

## 4.1 Chỉ số cơ bản

### block_rate
Tỷ lệ candidate bị gate này chặn hoặc soft-fail.

### block_share
Tỷ trọng gate này trong tổng số soft/hard blocks.

### survived_after_soft_rate
Nếu gate là soft, tỷ lệ candidate vẫn mở được lệnh.

### missed_opportunity_score
Gate chặn candidate, nhưng shadow/follow-up cho thấy sau đó đi đúng hướng tốt.

### protective_value
Gate chặn candidate, và follow-up cho thấy nếu vào lệnh thì dễ stopout / outcome xấu.

### fast_stopout_risk
Các lệnh đi qua gate này rồi mở ra có bị stop sớm nhiều không.

### pnl_delta
Ảnh hưởng tương đối của gate lên avg pnl / avg R của các lệnh đi qua nó.

---

# 5. Gate tuning score

## Công thức gợi ý

```text
overblocking_score =
  + w1 * block_share
  + w2 * missed_opportunity_score
  + w3 * stale_candidate_pressure
  - w4 * protective_value
  - w5 * fast_stopout_protection
```

Trong đó:
- stale_candidate_pressure tăng khi raw candidates có nhưng signals/opened thấp kéo dài
- protective_value cao nghĩa là gate đang cứu bot khỏi lệnh xấu

## Diễn giải
- score cao -> gate có xu hướng chặn quá tay
- score thấp hoặc âm -> gate đang hữu ích, không nên nới

---

# 6. Loại action tự động được phép

## 6.1 Với gate dạng mode
Có thể:
- hard -> soft
- soft -> hard (nếu rollout xấu)
- soft -> pass (chỉ khi rất tự tin, hiếm dùng)

## 6.2 Với gate dạng penalty
Có thể:
- giảm penalty khi gate đang overblock
- tăng penalty khi gate đang mở nhiều lệnh xấu

## 6.3 Với gate dạng threshold
Có thể:
- nới threshold
- siết threshold
- tạo threshold theo regime:
  - risk_off
  - balanced
  - high_momentum

---

# 7. Quy tắc auto-tuning an toàn

## 7.1 Chỉ điều chỉnh từng bước nhỏ
Ví dụ:
- penalty ±0.02 mỗi lần
- threshold ±5% mỗi lần
- hard -> soft chỉ với 1 gate mỗi TTL window

## 7.2 Mỗi gate có cooldown tuning
Ví dụ:
- 6h hoặc 12h mới được tune lại một lần

## 7.3 Mọi tuning đều là runtime override có TTL
Không ghi đè config gốc.

Ví dụ:
```json
{
  "gate_code": "ENTRY_LOW_VOLUME_SPIKE",
  "action": "threshold_relax",
  "previous": 1.30,
  "new": 1.05,
  "scope": "balanced,risk_off",
  "expires_at": "2026-03-22T12:00:00Z",
  "reason": "high overblocking_score + high stale_candidate_pressure"
}
```

## 7.4 Có rollback tự động
Nếu sau TTL:
- fast stopout tăng mạnh
- avg pnl xấu hơn nhiều
- win rate tụt mạnh

thì rollback override ngay.

---

# 8. Auto-tuning policy theo mức tự động hóa

## Mode 1 — Recommend only
Chỉ sinh proposal, không tự áp dụng.

## Mode 2 — Auto apply safe actions
Chỉ tự áp dụng:
- penalty +/- nhỏ
- threshold relax/tighten nhỏ
- chỉ trên soft gates đã allowlist

## Mode 3 — Auto apply advanced
Có thể tự chuyển hard -> soft cho một số gate đã được whitelisted rõ ràng.

Khuyến nghị rollout:
- paper: Mode 2
- live: Mode 1 hoặc Mode 2 rất hẹp

---

# 9. Gate priority ranking

Mỗi 15m hoặc 1h, engine sinh bảng ưu tiên gate theo 3 cột:
- freeze impact
- quality risk
- proposed action

Ví dụ:

| Rank | Gate | Freeze impact | Quality risk | Action |
|---|---|---:|---:|---|
| 1 | ENTRY_LOW_VOLUME_SPIKE | high | low-medium | relax threshold |
| 2 | ENTRY_WEAK_BODY | medium | low | reduce penalty |
| 3 | ENTRY_FAR_FROM_VWAP | medium | medium | keep |

Chỉ hiển thị top 5, không hiển thị hết toàn bộ mã nếu không cần.

---

# 10. Những gì cần hiển thị trên dashboard

## Chỉ giữ 5 khối chính

### Khối 1 — Bot Flow Health
Chỉ số cần xem:
- raw candidates
- signals fired
- opened
- soft blocked
- hard blocked
- stale candidate warning

Ý nghĩa:
- biết bot đang nghẽn hay thông

### Khối 2 — Top Blocking Gates
Chỉ hiển thị top 5 gate đang ảnh hưởng lớn nhất:
- gate_code
- block_share
- overblocking_score
- protective_value
- current_mode
- current_threshold/penalty

Ý nghĩa:
- biết phải nhìn gate nào trước

### Khối 3 — Auto Tuning Actions
Chỉ hiển thị:
- gate nào vừa được tune
- từ giá trị nào sang giá trị nào
- TTL còn bao lâu
- lý do tune
- trạng thái rollback risk

Ý nghĩa:
- biết hệ thống đang tự chỉnh gì

### Khối 4 — Outcome by Tier
Chỉ hiển thị A / B / C:
- n
- win rate
- avg R
- fast-stopout rate

Ý nghĩa:
- biết anti-freeze đang mở throughput mà có giữ quality hay không

### Khối 5 — Essential Portfolio Guardrails
Chỉ hiển thị:
- open trades / max slots
- exploration slots / quota
- daily PnL vs daily stop
- current bot edge band
- kill switch status

Ý nghĩa:
- biết còn không gian vận hành hay không

---

# 11. Những gì KHÔNG hiển thị

Không đưa lên dashboard chính:
- full raw decision logs
- toàn bộ rejected rows
- JSON quá dài mỗi cycle
- histogram rườm rà nếu không hỗ trợ quyết định
- chi tiết kỹ thuật shadow từng dòng
- danh sách đầy đủ gate không phát sinh trong cửa sổ

Các thứ này chỉ để trong script / expander sâu / debug mode.

---

# 12. Định nghĩa proposal quality

Mỗi proposal tuning phải có 3 nhãn:
- confidence
- expected throughput gain
- expected quality risk

Ví dụ:

```json
{
  "gate_code": "ENTRY_LOW_VOLUME_SPIKE",
  "proposal": "relax threshold 1.30 -> 1.05 for balanced/risk_off",
  "confidence": "medium",
  "expected_throughput_gain": "high",
  "expected_quality_risk": "low-medium"
}
```

---

# 13. Pseudocode engine

```python
recent = load_recent_gate_data(hours_24=24, hours_7d=168)
flow = load_flow_health()

for gate in tunable_gates:
    metrics = compute_gate_metrics(gate, recent, flow)
    score = compute_overblocking_score(metrics)
    proposal = maybe_build_tuning_proposal(gate, metrics, score)
    if proposal:
        save_proposal(proposal)
        if auto_mode_allows(proposal):
            apply_runtime_override_with_ttl(proposal)

for active_override in active_overrides:
    outcome = evaluate_override_outcome(active_override)
    if should_rollback(active_override, outcome):
        rollback_override(active_override)
    elif should_decay(active_override, outcome):
        decay_override(active_override)
```

---

# 14. File-level triển khai cho Cursor

## Tạo mới
- `core/observability/gate_tuning_registry.py`
- `core/observability/gate_impact_analyzer.py`
- `core/observability/gate_tuning_engine.py`
- `core/observability/gate_tuning_store.py`
- `core/observability/gate_tuning_policy.py`

## Mở rộng
- `core/observability/runtime_override_store.py`
- `core/observability/gate_penalty_coverage.py`
- `core/observability/anti_freeze_metrics.py`
- `apps/dashboard/app.py`

## Script
- `scripts/report_gate_tuning_candidates.py`
- `scripts/report_gate_tuning_outcomes.py`

---

# 15. Luồng rollout khuyến nghị

## Phase 1
- chỉ recommend
- chưa auto apply
- xác minh ranking top blocking gates hợp lý

## Phase 2
- auto apply penalty/threshold nới nhẹ
- chỉ paper
- TTL ngắn (60–120 phút)

## Phase 3
- auto apply cho live ở scope hẹp
- chỉ top liquidity
- chỉ soft gates low-risk

## Phase 4
- thêm regime-specific tuning
- thêm rollback theo outcome thực

---

# 15b. Implementation status (repo)

Đã triển khai **Phase 1 (recommend-only)**:

- `core/observability/gate_impact_analyzer.py` — cửa sổ 24h, đếm gate tunable, stale 4h, snapshot flow mới nhất.
- `core/observability/gate_tuning_store.py` — `storage/gate_tuning_store.json`.
- `core/observability/gate_tuning_engine.py` — ranking, `overblocking_score` (block_share + stale; missed/protective = 0).
- `scripts/report_gate_tuning_candidates.py` — chạy engine, `--no-persist` tùy chọn.
- `scripts/report_gate_tuning_outcomes.py` — đọc store (chưa có outcome TTL).
- `apps/dashboard/app.py` — khối **Vận hành essential — Gate tuning v1** (5 mục theo §10).
- `scripts/report_penalty_tier_outcomes.py` — dùng `tier_outcome_metrics.tier_outcome_summary`.

Chưa làm: auto-apply + TTL rollback (Phase 2+).

---

# 16. Acceptance criteria

Hệ thống đạt nếu:
1. Tự xếp hạng được top gates đang gây overblocking.
2. Chỉ hiển thị các khối thông tin phục vụ quyết định, không spam log.
3. Có thể tự sinh proposal tuning với confidence và TTL.
4. Có rollback tự động khi tuning làm quality xấu đi.
5. Sau rollout paper, raw candidates -> signals fired -> opened cải thiện mà fast-stopout không tăng đột biến.

---

# 17. Kết luận

Mục tiêu không phải là bot mở nhiều lệnh nhất.

Mục tiêu là:
- bot không bị nghẽn vô lý
- gate nào đang chặn quá tay sẽ bị phát hiện
- tuning được áp dụng nhỏ, có TTL, có rollback
- dashboard chỉ hiển thị những gì giúp ra quyết định nhanh

Hệ thống này sẽ biến anti-freeze từ cơ chế phản ứng thụ động thành một lớp **tự tối ưu gate có kiểm soát**.

