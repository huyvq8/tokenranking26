# Gate Tuning Phase 3 Baseline And Override (v1)

## Mục tiêu

Hoàn thiện 2 nút cổ chai còn thiếu để Gate Tuning Phase 3 đi từ skeleton sang engine paper thật sự dùng được:

1. **baseline snapshot thật** trước khi apply
2. **runtime override apply/revert thật** thay cho stub

Phase này vẫn giữ nguyên tinh thần bảo thủ:
- paper first
- 1 gate / 1 action nhỏ / 1 TTL
- không đụng config gốc
- mọi thay đổi đều phải revert được

---

# 1. Bối cảnh hiện tại

## Đã có
- lifecycle + state machine
- phase3 config + validation
- apply/review/rollback runner skeleton
- script `run_gate_tuning_phase3_once.py`
- store patch theo `proposal_id`
- dry-run mặc định

## Chưa có
- baseline snapshot lấy từ data/runtime thật
- runtime override writer/reverter thật
- `override_ref` có nghĩa thực sự
- review delta dựa trên baseline thật

Nếu chưa có 2 phần này thì phase 3 chỉ mới là khung workflow, chưa phải engine thử nghiệm thật.

---

# 2. Mục tiêu cụ thể của file này

## 2.1 Baseline snapshot thật
`capture_baseline_snapshot_for_apply(...)` phải lấy được metric thật từ dữ liệu paper hiện có, không dùng placeholder.

## 2.2 Runtime override thật
Apply runner phải ghi được override runtime thật, có TTL, có scope, và rollback runner phải revert đúng override đó.

## 2.3 Không thay đổi cycle.py ở bước này
Ưu tiên viết theo hướng:
- module độc lập
- script chạy được
- hook vào cycle/runtime config thông qua store/config loader hiện có

Chỉ khi baseline + override ổn mới tính tới việc auto schedule hoặc gắn sâu hơn.

---

# 3. Baseline snapshot thật

## 3.1 Module cần hoàn thiện
- `core/observability/gate_tuning_phase3_baseline.py`
- `core/observability/gate_tuning_phase3_metrics.py`

## 3.2 Nguyên tắc
Baseline phải là snapshot ngay trước apply, trong cửa sổ cố định theo config.

Không dùng:
- số liệu đoán
- số liệu của proposal cũ
- số liệu stale không rõ window

## 3.3 Nguồn dữ liệu ưu tiên

### A. Throughput metrics
Lấy từ `cycle_execution_summary` / logs tương đương:
- raw candidates average
- signals fired average
- opened average
- soft blocked average
- hard blocked average

### B. Quality metrics
Lấy từ closed trades / journal / analytics hiện có:
- fast stopout rate
- avg realized R
- avg pnl/trade
- close trade count

### C. Scope
Phase 3 đầu tiên nên đo theo **paper portfolio global**, không cần map riêng theo từng gate.

Lý do:
- dễ triển khai
- đủ để đánh giá apply đầu tiên
- tránh overfit sớm

---

# 4. Baseline contract

## 4.1 Hàm chính

```python
def capture_baseline_snapshot_for_apply(
    proposal: dict,
    cfg: dict,
    now_utc: datetime | None = None,
) -> dict:
    ...
```

## 4.2 Output bắt buộc

```json
{
  "captured_at": "2026-03-22T10:00:00Z",
  "baseline_window_hours": 24,
  "metrics": {
    "raw_candidates_avg": 3.2,
    "signals_fired_avg": 0.9,
    "opened_avg": 0.4,
    "soft_blocked_avg": 1.8,
    "hard_blocked_avg": 0.6,
    "fast_stopout_rate": 0.41,
    "avg_realized_r": 0.08,
    "avg_pnl_per_trade": 0.62,
    "close_trade_count": 17
  },
  "missing_metrics": [],
  "note": null
}
```

## 4.3 Validation
`validate_baseline_at_apply(...)` phải fail nếu thiếu metric bắt buộc trong `required_metrics` từ config.

---

# 5. Cách lấy throughput metrics

## 5.1 Hàm helper đề xuất

```python
def load_baseline_throughput_metrics(window_hours: int, now_utc=None) -> dict:
    ...
```

## 5.2 Nguồn dữ liệu
Đọc từ nguồn đã có dùng cho anti-freeze / gate impact:
- `cycle_execution_summary`
- hoặc nguồn log summary mà dashboard đang đọc

## 5.3 Metric definitions

### raw_candidates_avg
Trung bình `raw_candidates_count` trong cửa sổ.

### signals_fired_avg
Trung bình `signals_fired_count` trong cửa sổ.

### opened_avg
Trung bình `opened_count` trong cửa sổ.

### soft_blocked_avg
Trung bình `anti_freeze.soft_blocked_count` trong cửa sổ.

### hard_blocked_avg
Trung bình `anti_freeze.hard_blocked_count` trong cửa sổ.

## 5.4 Trường hợp thiếu field
Nếu summary cũ không có đủ field:
- bỏ vào `missing_metrics`
- không bịa số
- để validator quyết định có cho apply hay không

---

# 6. Cách lấy quality metrics

## 6.1 Hàm helper đề xuất

```python
def load_baseline_quality_metrics(window_hours: int, now_utc=None) -> dict:
    ...
```

## 6.2 Metric definitions

### fast_stopout_rate
Tỷ lệ lệnh đóng trong vòng `fast_stop_minutes` từ open đến close, lấy từ closed trades trong cửa sổ.

### avg_realized_r
Trung bình realized R của lệnh đóng có dữ liệu R hợp lệ.

### avg_pnl_per_trade
Trung bình pnl/trade của lệnh đóng trong cửa sổ.

### close_trade_count
Số lệnh đóng dùng cho review.

## 6.3 Nguồn dữ liệu
Ưu tiên reuse logic hiện có từ:
- `tier_outcome_metrics`
- analytics / trades service
- DB trades table / repository hiện có

Không nên copy-paste logic tính lại nếu đã có helper phù hợp.

## 6.4 Nếu không đủ dữ liệu đóng lệnh
Vẫn trả baseline object nhưng:
- `close_trade_count` thấp
- metric thiếu vào `missing_metrics`
- validator có thể block apply nếu config yêu cầu đủ quality metrics

---

# 7. Runtime override thật

## 7.1 Mục tiêu
Thay stub `gate_tuning_override:not_implemented` bằng cơ chế ghi override runtime thật, có TTL và revert được.

## 7.2 Nguyên tắc
- không sửa file config repo
- chỉ ghi vào runtime override store / source đã có
- override phải tra cứu được bằng `override_ref`
- revert phải idempotent

## 7.3 Module cần tạo
- `core/observability/gate_tuning_phase3_override.py`

---

# 8. Override contract

## 8.1 Hàm apply

```python
def apply_runtime_override_for_proposal(
    proposal: dict,
    cfg: dict,
    now_utc: datetime | None = None,
) -> dict:
    ...
```

## 8.2 Output

```json
{
  "override_ref": "gtp3:ENTRY_LOW_VOLUME_SPIKE:20260322T100000Z:abcd1234",
  "store": "runtime_override_store",
  "applied_at": "2026-03-22T10:00:00Z",
  "expires_at": "2026-03-22T11:30:00Z",
  "override_payload": {
    "gate_code": "ENTRY_LOW_VOLUME_SPIKE",
    "proposal_id": "abcd1234",
    "proposal_type": "threshold_relax",
    "old_value": 1.30,
    "new_value": 1.05,
    "paper_only": true
  }
}
```

## 8.3 Hàm revert

```python
def revert_runtime_override(
    override_ref: str,
    proposal: dict | None = None,
    now_utc: datetime | None = None,
) -> dict:
    ...
```

## 8.4 Revert output

```json
{
  "override_ref": "...",
  "reverted": true,
  "reverted_at": "2026-03-22T11:40:00Z",
  "note": null
}
```

---

# 9. Override storage strategy

## 9.1 Không tạo store mới nếu đã có runtime_override_store phù hợp
Ưu tiên reuse `runtime_override_store.py` nếu có thể lưu được:
- override TTL
- payload theo gate
- lookup theo ref
- remove / expire / revert

## 9.2 Nếu store hiện tại chưa đủ
Chỉ mở rộng vừa đủ để hỗ trợ:
- create override
- fetch override by ref
- list active overrides
- remove/revert override

## 9.3 Proposal-specific namespacing
Mỗi override phase 3 nên có namespacing rõ:
- prefix `gtp3:`
- kèm `gate_code`
- kèm `proposal_id`

---

# 10. Mapping proposal -> override action

## Chỉ support action đơn lẻ

### threshold_relax
Ví dụ:
- gate: `ENTRY_LOW_VOLUME_SPIKE`
- old threshold: `1.30`
- new threshold: `1.05`

### threshold_tighten
Ví dụ siết lại nếu proposal kiểu quality protection.

### penalty_reduce
Ví dụ penalty 0.08 -> 0.06

### penalty_increase
Ví dụ penalty 0.06 -> 0.08

### hard_to_soft
Chỉ nếu Phase 3 config whitelist rõ và validator cho phép.

## Không support trong bước này
- multi-action apply
- mode + threshold cùng lúc
- cross-gate bundle

---

# 11. Hook runtime override vào config đọc thực tế

## Mục tiêu
Khi gate logic chạy, nó phải đọc được override phase 3 nếu còn hiệu lực.

## Cách làm đề xuất
Mở rộng loader/resolver hiện đang đọc penalty/gate config để merge thêm runtime overrides phase 3:
- đọc config gốc
- đọc runtime override active
- apply overlay theo gate_code + proposal_type
- nếu TTL hết thì bỏ qua

## Quan trọng
Bước này không cần cắm vào `cycle.py` trực tiếp, nếu đã có chỗ load gate config tập trung.
Nếu chưa có resolver tập trung, tạo helper mới:
- `resolve_effective_gate_tuning_config(...)`

---

# 12. Update apply runner

## 12.1 Khi live apply thật
`run_apply_once(...)` phải làm theo đúng thứ tự:
1. chọn proposal eligible
2. capture baseline thật
3. validate baseline
4. apply runtime override thật
5. patch store sang `applied`
6. ghi `application.override_ref`
7. ghi decision log `gate_tuning_applied`

## 12.2 Nếu apply override fail
- không update status
- ghi skipped reason
- không để row ở trạng thái nửa vời

---

# 13. Update rollback runner

## 13.1 Khi rollback live
`run_rollback_once(...)` phải:
1. lấy `override_ref`
2. gọi `revert_runtime_override(...)`
3. nếu revert OK thì patch `status = rolled_back`
4. ghi `outcome_review` note nếu cần
5. log `gate_tuning_rollback`

## 13.2 Nếu override đã hết TTL tự nhiên
Vẫn coi là rollback logic hợp lệ nếu outcome xấu, nhưng note:
- `override_already_expired_before_revert = true`

---

# 14. Update review runner

## 14.1 Sau khi baseline thật có mặt
Review runner có thể bắt đầu dùng baseline thực để tính delta:
- throughput_gain
- fast_stopout_delta
- avg_r_delta
- avg_pnl_delta

## 14.2 Chưa cần làm quá sâu trong file này
Chỉ cần đảm bảo baseline schema đủ để review runner dùng được.

---

# 15. Decision log events

Khi baseline/override thật được implement, các event sau phải usable:
- `gate_tuning_applied`
- `gate_tuning_rollback`
- `gate_tuning_review_completed`

Payload tối thiểu của `gate_tuning_applied`:
- proposal_id
- gate_code
- proposal_type
- old_value
- new_value
- override_ref
- applied_at
- expires_at
- baseline summary ngắn

Payload tối thiểu của `gate_tuning_rollback`:
- proposal_id
- gate_code
- override_ref
- reverted_at
- decision_reason

---

# 16. Error handling bắt buộc

## 16.1 Baseline errors
- thiếu cycle summary
- thiếu trades close data
- thiếu required metrics
- window không đủ data

Hành vi:
- apply fail an toàn
- không update status
- trả skipped reason rõ ràng

## 16.2 Override errors
- proposal_type không được hỗ trợ
- không lấy được old value
- không ghi được runtime override store
- override ref trùng bất thường

Hành vi:
- apply fail an toàn
- không update status

## 16.3 Revert errors
- không tìm thấy override ref
- override store hỏng
- TTL đã hết trước khi revert

Hành vi:
- không crash toàn runner
- ghi note chi tiết trong result
- cho phép review runner tiếp tục proposal khác

---

# 17. Tests bắt buộc

## 17.1 Baseline tests
- đủ throughput metrics
- thiếu quality metrics theo config -> fail validate
- baseline window đúng theo config
- close_trade_count thấp nhưng metric đủ -> pass/fail theo config

## 17.2 Override apply tests
- apply threshold_relax thành công -> có `override_ref`
- apply penalty_reduce thành công
- unsupported action -> fail
- duplicate active override same gate -> reject nếu config không cho

## 17.3 Override revert tests
- revert thành công
- revert idempotent lần 2 -> không crash
- override đã expired -> trả note phù hợp

## 17.4 Apply runner integration tests
- dry-run không sửa store
- live apply với baseline thật + override thật -> row sang `applied`
- apply fail baseline -> row giữ `proposed`
- apply fail override -> row giữ `proposed`

---

# 18. Thứ tự implement cho Cursor

## Bước 1
Hoàn thiện `gate_tuning_phase3_metrics.py` để load throughput + quality metrics thật.

## Bước 2
Hoàn thiện `gate_tuning_phase3_baseline.py` với output baseline chuẩn.

## Bước 3
Tạo `gate_tuning_phase3_override.py` để apply/revert runtime override thật.

## Bước 4
Nối `gate_tuning_phase3_apply_runner.py` với baseline + override thật.

## Bước 5
Nối `gate_tuning_phase3_rollback.py` với revert thật.

## Bước 6
Mở rộng tests + xác nhận `run_gate_tuning_phase3_once.py --live` chạy được trên paper.

---

# 19. Acceptance criteria

Hoàn thành bước này khi:
1. `capture_baseline_snapshot_for_apply()` lấy được baseline thật từ dữ liệu hiện có.
2. Apply runner live không còn dùng stub baseline.
3. `apply_runtime_override_for_proposal()` ghi override thật, có `override_ref`, có TTL.
4. Rollback runner revert được override theo `override_ref`.
5. Store row chuyển `proposed -> applied` chỉ khi baseline + override đều thành công.
6. Không có thay đổi nào ghi vào config repo gốc.
7. `run_gate_tuning_phase3_once.py --live` dùng được trên paper với ít nhất một action đơn lẻ được hỗ trợ.

---

# 20. Kết luận

Phase 3 chỉ thực sự bắt đầu khi bot có thể:
- đo baseline thật
- thử một tuning nhỏ bằng override thật
- review delta sau apply
- và rollback đúng override đó

File này là cầu nối biến Phase 3 từ skeleton thành **vòng thí nghiệm thực sự trên paper**.

---

# 21. Trạng thái triển khai (repo)

- **Baseline thật**: `gate_tuning_phase3_metrics.py` (throughput + quality) và `capture_baseline_snapshot_for_apply` trong `gate_tuning_phase3_baseline.py`; runner mở `SessionLocal` khi `db_session` không truyền.
- **Override thật**: `storage/gate_tuning_phase3_overrides.json`; `apply_runtime_override_for_proposal` / `revert_runtime_override`; penalty gốc qua `resolve_gate_mode_and_penalty_core`, luồng entry dùng `resolve_gate_mode_and_penalty` (merge overlay khi soft).
- **Apply runner**: `gate_tuning_phase3_apply_runner.py` — baseline + validate → chỉ patch store khi override apply OK; `log_decision("gate_tuning_applied", ...)`.
- **Rollback runner**: `gate_tuning_phase3_rollback.py` — revert theo `runtime_override_ref`; `log_decision("gate_tuning_rollback", ...)`.
- **Validate/config**: `required_metrics` khớp §4.2; từ chối metric bắt buộc = `null`; tùy chọn `baseline.fail_on_non_empty_missing_metrics`.
- **Chưa gắn** `cycle.py` (theo scope tài liệu).

