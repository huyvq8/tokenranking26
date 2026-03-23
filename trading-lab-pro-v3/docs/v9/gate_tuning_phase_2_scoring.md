# Gate Tuning Phase 2 Scoring (v1)

## Mục tiêu

Nâng Gate Tuning từ mức:
- detect + rank + propose dựa trên `block_share` + `stale_pressure`

lên mức:
- chấm điểm gate có ngữ cảnh hơn
- biết phân biệt gate đang **chặn quá tay** với gate đang **bảo vệ bot**
- tạo `proposal_confidence` đủ tốt để chuẩn bị cho phase auto-apply sau này

Phase này vẫn là **recommend-first**. Chưa auto-apply tuning.

---

# 1. Những gì phase 1 đã có

## Đã có
- tunable gate registry
- 24h gate impact analyzer
- top gate ranking
- proposal store
- essential dashboard
- overblocking score cơ bản dựa trên:
  - block_share
  - stale_candidate_pressure

## Chưa có
- protective_value
- missed_opportunity_score
- proposal_confidence
- score decomposition rõ ràng cho từng proposal

---

# 2. Mục tiêu phase 2

Phase 2 phải trả lời được 3 câu hỏi:

## 2.1 Gate này block nhiều, nhưng có đang block đúng không?
Nếu gate chặn nhiều và follow-up cho thấy phần lớn các case bị chặn sau đó đi xấu, gate này có giá trị bảo vệ cao.

## 2.2 Gate này có đang bỏ lỡ cơ hội tốt không?
Nếu gate chặn nhiều và follow-up cho thấy nhiều case sau đó đi đúng hướng tốt, gate này đang overblock.

## 2.3 Proposal tuning này đáng tin đến đâu?
Nếu sample ít hoặc outcome mâu thuẫn, proposal confidence phải thấp.

---

# 3. Dữ liệu sử dụng

## Bắt buộc dùng
- `decision_log.jsonl`
  - `entry_rejected`
  - `entry_gate_soft_fail`
  - `entry_opened`
- `shadow_outcome`
- `cycle_execution_summary`
- closed trade outcomes
- `penalty_tier_at_entry`
- `entry_decision_trace`

## Không cần dùng ở phase 2
- model phức tạp
- fit thống kê nặng
- dữ liệu multi-month nếu chưa cần

Phase này dùng heuristic có kiểm soát là đủ.

---

# 4. Chỉ số mới cần tính

## 4.1 missed_opportunity_score

### Ý nghĩa
Gate chặn candidate, nhưng follow-up cho thấy nếu vào lệnh thì nhiều khả năng đã đi đúng hướng đủ tốt.

### Dữ liệu đầu vào
Ưu tiên theo thứ tự:
1. `shadow_outcome`
2. replay/follow-up event của reject hoặc soft-fail
3. nếu chưa có thì để null / low confidence

### Heuristic gợi ý
Với mỗi gate:
- lấy các event bị gate chặn hoặc soft-fail trong cửa sổ 24h / 7d
- xem follow-up outcome sau các horizon:
  - 15m
  - 1h
  - 4h
- định nghĩa một case là `missed_good` nếu:
  - chạm TP giả định trước SL giả định
  - hoặc đạt move thuận đủ ngưỡng mà không stopout sớm

### Score gợi ý

```text
missed_opportunity_score =
  weighted_rate_of_missed_good_cases
```

Có thể chuẩn hóa về 0..1.

---

## 4.2 protective_value

### Ý nghĩa
Gate chặn candidate, và follow-up cho thấy nếu vào thì khả năng stopout nhanh hoặc outcome xấu cao.

### Heuristic gợi ý
Với mỗi gate:
- lấy các reject/soft-fail case có follow-up
- xem bao nhiêu case:
  - đi ngược sớm
  - stopout proxy nhanh
  - không tạo move thuận đáng kể

### Score gợi ý

```text
protective_value =
  weighted_rate_of_bad_blocked_cases
```

Chuẩn hóa về 0..1.

---

## 4.3 quality_risk_if_relaxed

### Ý nghĩa
Nếu nới gate này, risk chất lượng có thể xấu đi đến mức nào.

### Nguồn gần đúng ở phase 2
Dùng proxy từ:
- các lệnh đã mở đi qua soft gate này
- các lệnh tier B/C liên quan gate này
- fast-stopout rate
- avg realized R / pnl

### Score gợi ý
- low
- medium
- high

Phase 2 chưa cần numeric quá chi tiết; categorical là đủ.

---

## 4.4 proposal_confidence

### Ý nghĩa
Độ tin cậy của proposal.

### Phụ thuộc vào
- sample size
- consistency giữa 24h và 7d
- coverage có follow-up hay không
- gate có đang thật sự xuất hiện nhiều không
- outcome direction có rõ không

### Output
- low
- medium
- high

---

# 5. Công thức scoring mới

## 5.1 overblocking_score phase 2

Mở rộng từ phase 1:

```text
overblocking_score =
  + w1 * block_share
  + w2 * stale_candidate_pressure
  + w3 * missed_opportunity_score
  - w4 * protective_value
```

Trong đó:
- `block_share`: gate xuất hiện nhiều trong soft/hard blocks
- `stale_candidate_pressure`: bot có raw candidates nhưng không fire/open đủ lâu
- `missed_opportunity_score`: gate có vẻ chặn nhầm kèo tốt
- `protective_value`: gate đang cứu bot khỏi lệnh xấu

## 5.2 Gợi ý trọng số ban đầu

```text
w1 = 0.35
w2 = 0.20
w3 = 0.30
w4 = 0.25
```

Không cần quá tối ưu ở phase 2. Quan trọng là có decomposition rõ.

---

# 6. Score decomposition bắt buộc

Mỗi proposal phải lưu breakdown, không chỉ 1 score cuối.

Ví dụ:

```json
{
  "gate_code": "ENTRY_LOW_VOLUME_SPIKE",
  "score_components": {
    "block_share": 0.42,
    "stale_candidate_pressure": 0.80,
    "missed_opportunity_score": 0.61,
    "protective_value": 0.18
  },
  "overblocking_score": 0.57,
  "proposal_confidence": "medium"
}
```

Lợi ích:
- dễ giải thích proposal
- dễ debug ranking sai
- chuẩn bị cho phase auto-apply

---

# 7. Heuristic follow-up outcome

## 7.1 Chuẩn hóa outcome buckets

Mỗi blocked candidate cần được xếp vào 1 trong các bucket:
- `missed_good`
- `likely_neutral`
- `protected_bad`
- `unknown`

## 7.2 Logic gần đúng gợi ý

### missed_good
- giá đi đúng hướng đủ mạnh trong horizon 1h hoặc 4h
- không có adverse move lớn trước đó
- hoặc TP proxy đạt trước SL proxy

### protected_bad
- adverse move lớn sớm
- stopout proxy nhanh
- không có favorable excursion đáng kể

### likely_neutral
- dao động nhỏ, không rõ edge

### unknown
- thiếu dữ liệu / follow-up chưa đủ

---

# 8. Tách score theo horizon

Không nên chỉ dùng 1 horizon.

Tính riêng:
- 15m
- 1h
- 4h

Sau đó gộp có trọng số, ví dụ:

```text
missed_opportunity_score =
  0.2 * score_15m + 0.5 * score_1h + 0.3 * score_4h
```

Lý do:
- 15m giúp thấy fast reversal/noise
- 1h gần với execution cycle
- 4h giúp tránh kết luận quá sớm

---

# 9. Proposal confidence

## 9.1 Công thức heuristic

Một proposal chỉ nên có confidence cao nếu:
- sample size đủ lớn
- có follow-up outcome cho phần lớn sample
- missed/protective nghiêng rõ về một hướng
- 24h và 7d không mâu thuẫn mạnh

## 9.2 Rules gợi ý

### High
- sample >= 25
- follow-up coverage >= 70%
- overblocking_score rõ ràng
- missed_opportunity_score và protective_value không mâu thuẫn mạnh

### Medium
- sample >= 10
- follow-up coverage >= 40%
- tín hiệu nghiêng nhưng chưa quá mạnh

### Low
- sample ít
- follow-up coverage thấp
- outcome lẫn lộn

---

# 10. Proposal text phase 2

Proposal không chỉ nói “nới gate”, mà phải kèm lý do rõ.

Ví dụ:

```json
{
  "gate_code": "ENTRY_LOW_VOLUME_SPIKE",
  "proposal": "Relax threshold nhẹ ở balanced/risk_off",
  "reason_summary": "Block share cao, stale pressure cao, missed opportunity cao hơn protective value",
  "proposal_confidence": "medium",
  "expected_throughput_gain": "high",
  "expected_quality_risk": "low-medium"
}
```

---

# 11. Gate categories và policy phase 2

## 11.1 Category A — volume / body / timing mềm
Ví dụ:
- ENTRY_LOW_VOLUME_SPIKE
- ENTRY_WEAK_BODY
- ENTRY_LATE_EXTENSION

Cho phép đề xuất:
- giảm penalty
- nới threshold
- chuyển hard -> soft nếu đã whitelist

## 11.2 Category B — context mềm
Ví dụ:
- một số CONTEXT_GATE_* mềm

Cho phép đề xuất:
- nới threshold theo regime
- giảm penalty

## 11.3 Category C — structural / data / executor hard
Ví dụ:
- STRUCTURE_BREAK hard
- NATIVE_FIELDS_MISSING
- cooldown hard
- margin / precision invalid

Không được sinh proposal nới.

---

# 12. Store schema cần mở rộng

Mở rộng `storage/gate_tuning_store.json` để lưu đủ cho phase sau.

Mỗi proposal record nên có:

```json
{
  "proposal_id": "uuid",
  "created_at": "...",
  "window_hours": 24,
  "gate_code": "ENTRY_LOW_VOLUME_SPIKE",
  "current_mode": "soft",
  "current_penalty": 0.06,
  "current_threshold": 1.30,
  "proposal_type": "threshold_relax",
  "proposed_value": 1.05,
  "score_components": {
    "block_share": 0.42,
    "stale_candidate_pressure": 0.80,
    "missed_opportunity_score": 0.61,
    "protective_value": 0.18
  },
  "overblocking_score": 0.57,
  "proposal_confidence": "medium",
  "expected_throughput_gain": "high",
  "expected_quality_risk": "low-medium",
  "followup_coverage": 0.52,
  "sample_size": 31,
  "status": "proposed"
}
```

Dù chưa auto-apply, nên chuẩn bị schema ngay để đỡ sửa lại.

---

# 13. Module cần tạo / mở rộng

## Tạo mới
- `core/observability/gate_followup_outcomes.py`
- `core/observability/gate_scoring_models.py`

## Mở rộng
- `core/observability/gate_impact_analyzer.py`
- `core/observability/gate_tuning_engine.py`
- `core/observability/gate_tuning_store.py`
- `scripts/report_gate_tuning_candidates.py`
- `scripts/report_gate_tuning_outcomes.py`
- `apps/dashboard/app.py`

---

# 14. Trách nhiệm từng module

## gate_followup_outcomes.py
Nhiệm vụ:
- gom reject / soft-fail events theo gate
- nối sang shadow/follow-up outcomes
- tính bucket:
  - missed_good
  - protected_bad
  - likely_neutral
  - unknown
- tính coverage theo horizon

## gate_scoring_models.py
Nhiệm vụ:
- helper tính:
  - missed_opportunity_score
  - protective_value
  - proposal_confidence
  - expected_throughput_gain
  - expected_quality_risk

## gate_tuning_engine.py
Nhiệm vụ:
- gọi analyzer + follow-up outcomes
- tính score phase 2
- sinh proposal có decomposition
- rank top gates

---

# 15. Script outputs

## report_gate_tuning_candidates.py
Nên in:
- top 5 proposals
- score breakdown
- confidence
- sample size
- follow-up coverage
- why_now

## report_gate_tuning_outcomes.py
Khi phase 2 xong, nên in:
- proposals gần nhất
- confidence distribution
- gate nào lặp lại nhiều lần
- top gates theo overblocking_score 24h / 7d

---

# 16. Dashboard additions tối thiểu

Không phá triết lý essential-only.

Chỉ thêm vào block Top Blocking Gates:
- `why_now`
- `confidence`

Và block Last Proposals:
- `proposal_confidence`
- `sample_size`
- `followup_coverage`

Không cần thêm bảng raw outcome dài.

---

# 17. Acceptance criteria

Phase 2 đạt nếu:
1. Mỗi gate proposal có `missed_opportunity_score` và `protective_value` hoặc ghi rõ thiếu coverage.
2. Mỗi proposal có `proposal_confidence`.
3. Ranking không chỉ dựa vào block share nữa.
4. Dashboard vẫn gọn, nhưng giải thích được vì sao gate nằm top.
5. Store schema đủ dùng cho phase auto-apply sau này.

---

# 18. Thứ tự implement khuyến nghị cho Cursor

## Bước 1
Tạo `gate_followup_outcomes.py` và bucket blocked cases thành missed/protected/neutral/unknown.

## Bước 2
Tạo `gate_scoring_models.py` để tính missed/protective/confidence.

## Bước 3
Mở rộng `gate_tuning_engine.py` để rank theo phase 2 scoring.

## Bước 4
Mở rộng store schema và scripts.

## Bước 5
Cập nhật dashboard, chỉ thêm 2-3 field cần thiết.

---

# 19. Kết luận

Phase 1 cho biết gate nào đang chặn nhiều.

Phase 2 phải cho biết:
- gate nào đang chặn nhầm
- gate nào đang bảo vệ đúng
- proposal nào đáng tin

Chỉ khi có 3 thứ này, hệ thống mới đủ nền để bước sang auto-apply an toàn ở phase tiếp theo.

---

## 20. Implementation status (repo)

Đã triển khai **Phase 2 recommend-first** (chưa auto-apply):

| Module | Nội dung |
|--------|-----------|
| `core/observability/gate_followup_outcomes.py` | Gom reject/soft-fail theo gate; nối `shadow_outcome` (cùng symbol+strategy, trong 4h sau block); bucket `missed_good` / `protected_bad` / `likely_neutral`; horizon 15m/1h/4h có trọng số 0.2/0.5/0.3. |
| `core/observability/gate_scoring_models.py` | `score_components`, `overblocking` phase 2, `proposal_confidence`, `expected_*`, `quality_risk_if_relaxed`, `why_now`, `reason_summary`. |
| `core/observability/gate_tuning_engine.py` | `build_ranking` + `compute_ranking_bundle`; proposals có `score_components`, `proposal_confidence`, `sample_size`, `followup_coverage`, `reason_summary`. |
| `core/observability/gate_tuning_policy.py` | Mặc định weights 0.35 / 0.2 / 0.3 / 0.25. |
| `config/gate_tuning.v1.example.json` | Version 2 weights. |
| `gate_tuning_store` | `proposal_id`, `created_at`, fields phase 2 trên mỗi proposal. |
| Scripts + dashboard | `report_gate_tuning_candidates.py` (`report_summary`), `report_gate_tuning_outcomes.py` (confidence + đếm gate); dashboard block 2–3 cột `why_now`, `confidence`, missed/protective. |

**Lưu ý:** `missed_opportunity_score` / `protective_value` chỉ khác 0 khi có `shadow_outcome` khớp (bật `anti_freeze.shadow_mode.followup_enabled` và shadow pipeline). Không có follow-up → coverage thấp → `proposal_confidence` thường `low`.

**Trước Phase 3 (auto-apply):** xem `docs/v9/gate_tuning_phase_3_prep.md` (lifecycle TTL, outcome review sau apply, scope, rollback) và `config/gate_tuning_phase3.v1.example.json`.

