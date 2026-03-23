# Gate tuning — Chuẩn bị Phase 3 (auto-apply an toàn)

Tài liệu này đóng **4 lỗ hổng** trước khi implement engine auto-apply: lifecycle TTL, outcome review sau apply, scope hẹp, rollback rõ ràng — và **nguyên tắc vận hành** (bảo thủ, baseline, confirm, single source of truth).

Phase 3 **chưa** bật trong worker cho tới khi script dry-run ổn. Repo hiện có:

- **Contract apply runner:** `docs/v9/gate_tuning_phase3_apply_runner.md`
- `core/observability/gate_tuning_phase3_apply_runner.py` — skeleton `run_apply_once` (dry-run mặc định)
- `core/observability/gate_tuning_phase3_review_runner.py` — skeleton `run_review_once`
- `core/observability/gate_tuning_phase3_rollback.py` — skeleton `run_rollback_once`
- `scripts/run_gate_tuning_phase3_once.py` — gọi runner độc lập (**không** `cycle.py`)
- `core/observability/gate_tuning_lifecycle.py` — status + `proposal_effective_status`, `ops_summary_from_proposals`
- `core/observability/gate_tuning_phase3_config.py` — `load_gate_tuning_phase3_config()`
- `core/observability/gate_tuning_phase3_validate.py` — conservative apply + baseline + `can_confirm_good`
- `config/gate_tuning_phase3.v1.example.json`
- `scripts/report_gate_tuning_ops.py` — ops summary (đọc cùng lifecycle)

---

## A. TTL lifecycle thật

### Trạng thái bắt buộc

| `status` | Ý nghĩa |
|----------|---------|
| `proposed` | Đề xuất đã ghi (recommend hoặc chờ apply). |
| `applied` | Override runtime đang hiệu lực (có `expires_at`). |
| `expired` | Hết TTL, override đã gỡ (tự động). |
| `rolled_back` | Gỡ sớm vì rule rollback hoặc operator. |
| `confirmed_good` | Sau review: chất lượng / throughput chấp nhận được. |
| `confirmed_bad` | Sau review: không nên giữ hoặc cần siết lại. |

### State machine (gợi ý)

```text
proposed ──apply──► applied ──TTL──► expired
                       │
                       ├── rollback rule / op ──► rolled_back
                       ├── post-apply review OK ──► confirmed_good
                       └── post-apply review NG ──► confirmed_bad
```

`expired`, `rolled_back`, `confirmed_good`, `confirmed_bad` là **terminal** (không chuyển tiếp sang `applied` lại trên cùng `proposal_id`; tune lại → `proposal_id` mới).

### Schema gợi ý trên mỗi record (store)

- `status` (string) — **nguồn thật duy nhất** cho trạng thái (xem §G).
- `application`: khi `applied` — `applied_at`, `expires_at`, `ttl_minutes`, `runtime_override_ref`, `scope`, **`action_types`** (chỉ một phần tử nếu `one_action_per_apply`)
- `baseline_at_apply`: snapshot **ngay trước** apply (xem §E)
- `outcome_review`: sau cửa sổ đo; `completed: true` khi đã quyết định terminal review

Chuyển trạng thái: `gate_tuning_lifecycle.can_transition`.

---

## B. Outcome review sau apply

Không chỉ follow-up của **blocked candidates** (Phase 2), sau apply cần so sánh **trước / sau** trên cùng portfolio + cửa sổ thời gian:

| Metric | Nguồn gợi ý | Ghi chú |
|--------|-------------|---------|
| Throughput | `cycle_execution_summary` | `signals_fired_count`, `opened_count` / giờ hoặc / cycle. |
| Fast stopout rate | DB closes + open time | Giống `tier_outcome_metrics` / guardrail dashboard. |
| Avg realized R | `Trade.realized_r_multiple` (closes trong cửa sổ) | Cần đủ sample. |
| Avg PnL (USD) | `Trade.pnl_usd` closes | Theo portfolio (Paper trước). |

Lưu `baseline_at_apply` và `outcome_review.post_window` (cùng keys) để tính **delta** và quyết định rollback / `confirmed_*`.

---

## C. Apply scope hẹp (bắt buộc Phase 3)

Cấu hình: `config/gate_tuning_phase3.v1.json` (xem `.example`).

- **Chỉ soft gates** trong whitelist (`auto_apply_allowed_gates`).
- **Top liquidity**: symbol phải thuộc tập (volume / snapshot).
- **Paper trước**: `allowed_execution_modes: ["paper"]` cho rollout đầu.
- **TTL ngắn**: 60–120 phút — chỉ runtime override, không sửa config gốc.

---

## D. Rollback rule rõ ràng

Ngưỡng trong `rollback_rules` (ví dụ):

| Rule | Ý nghĩa |
|------|---------|
| `fast_stopout_rate_rel_increase_max` | Fast stopout rate sau apply > baseline × (1 + X) → rollback. |
| `avg_realized_r_drop_max` | Avg R sau apply < baseline − Y → rollback. |
| `avg_pnl_per_trade_drop_usd_max` | Avg PnL mỗi close giảm quá Y USD → rollback. |
| `rollback_if_quality_risk_high` | Quality risk cao sau apply → rollback. |

Rollback: ghi lại runtime revert + log ngắn `gate_tuning_rollback` (implement ở rollback writer).

---

## E. Giữ khi sang engine thật — apply cực bảo thủ

1. **Một thay đổi nhỏ mỗi gate mỗi lần**  
   - Không **đổi mode + threshold** (hoặc penalty) trong cùng một apply.  
   - Không nới **nhiều gate** trong cùng một TTL: Phase 3 = **1 gate, 1 action nhỏ, 1 TTL, rồi review**.  
   - Config: `conservative_apply.one_action_per_apply`, `forbidden_action_combos`, `max_gates_with_active_ttl` + `apply_scope.max_concurrent_applied_tunings`.

2. **Baseline phải chụp trước apply thật sự**  
   - Không baseline “gần gần”.  
   - Ngay trước khi ghi override: snapshot có **`captured_at`**, **`baseline_window_hours`**, và đủ **`metrics`** trong `required_metrics` (throughput, fast stopout, avg R, avg pnl/trade).  
   - Validate: `gate_tuning_phase3_validate.validate_baseline_at_apply`.

3. **Không `confirmed_good` quá sớm**  
   - Một apply có thể tốt vài lệnh đầu rồi xấu sau.  
   - Bắt buộc: **`min_close_trades_for_confirmed_good`**, **`min_elapsed_minutes_for_confirmed_good`**, **`min_close_trades_before_any_confirmation`** (không confirm chỉ vì 1–2 trade đẹp).  
   - Check: `can_confirm_good(...)`.

4. **Status machine là nguồn thật**  
   - Dashboard / script / engine chỉ dùng **`proposal_effective_status(row)`** (= `row["status"]` hợp lệ) và **`can_transition`**.  
   - Không suy `applied` từ chỉ có `application` mà thiếu `status`.  
   - Pending review: **`is_pending_review`** (applied + đủ `min_review_minutes_after_apply` + `outcome_review` chưa `completed`).

---

## F. Thứ tự implement engine Phase 3 (khuyến nghị)

1. **Apply runner** — đọc `gate_tuning_phase3.v1.json`, chọn proposal eligible, validate conservative + baseline, apply runtime override, ghi `application` + `baseline_at_apply` + `expires_at`, **`status`: `proposed` → `applied`**.
2. **Review runner** — quét `applied` đủ review window, tính delta outcome, quyết định `confirmed_good` / `confirmed_bad` / `expired` (TTL) / chuyển sang rollback writer khi vi phạm rule.
3. **Rollback writer** — revert override, `status` → `rolled_back`, log `gate_tuning_rollback` (ngắn).
4. **Ops summary** — dashboard/script chỉ cần: **active applies**, **pending review**, **rolled_back gần đây**, **confirmed_good gần đây** → dùng **`ops_summary_from_proposals`** hoặc `scripts/report_gate_tuning_ops.py`.

---

## G. Ops summary (hợp đồng UI)

| View | Ý nghĩa |
|------|---------|
| `active_applies` | `status == applied` |
| `pending_review` | `applied` + đủ phút từ `application.applied_at` + `outcome_review` chưa hoàn tất |
| `recent_rolled_back` | `status == rolled_back`, sort theo `stored_at` |
| `recent_confirmed_good` | `status == confirmed_good`, sort theo `stored_at` |

---

## Liên kết code hiện có

- Store: `storage/gate_tuning_store.json`, `gate_tuning_store.py`
- Lifecycle: `gate_tuning_lifecycle.py`
- Config: `gate_tuning_phase3_config.py`
- Validate: `gate_tuning_phase3_validate.py`
- TTL pattern tham chiếu: `runtime_override_store.py` (khác domain gate tuning)

---

## Acceptance trước khi merge engine Phase 3

1. Mọi proposal có `status`; apply chỉ sau `validate_baseline_at_apply` + `validate_conservative_apply_actions`.
2. `confirmed_good` chỉ sau `can_confirm_good`.
3. UI/CLI dùng `proposal_effective_status` + `ops_summary_from_proposals`, không tự suy status.
4. Apply/review/rollback runners tách file rõ (dễ test).
