# Gate Tuning Phase 3 Engine (v1)

## Mục tiêu

Triển khai engine thật cho Gate Tuning Phase 3, dựa trên các contract/spec đã chốt ở Phase 3 prep.

Engine này phải làm được 4 việc theo đúng thứ tự:
1. apply runner
2. review runner
3. rollback writer
4. ops summary

Mục tiêu không phải tối ưu mạnh tay, mà là:
- tự áp dụng tuning nhỏ, có TTL, trong phạm vi rất hẹp
- đo outcome sau apply
- rollback khi quality xấu đi
- cập nhật lifecycle chuẩn, không phát sinh trạng thái mơ hồ

Phase này ưu tiên **paper-first**, rollout rất bảo thủ.

---

# 1. Nguyên tắc bất biến

## 1.1 Single source of truth cho trạng thái
Chỉ dùng:
- `row["status"]`
- `proposal_effective_status(...)`
- `can_transition(...)`

Không suy diễn trạng thái từ field rời rạc ở nơi khác.

## 1.2 Chỉ apply khi qua validate
Mọi apply phải qua:
- `validate_conservative_apply_actions(...)`
- `validate_baseline_at_apply(...)`
- `can_transition(current_status, "applied")`

Nếu fail một bước nào đó -> không apply.

## 1.3 Chỉ 1 gate / 1 action nhỏ / 1 TTL
Không cho phép một proposal:
- đổi mode + threshold cùng lúc
- đổi penalty + threshold cùng lúc
- hay chồng nhiều override trên cùng gate trong cùng một vòng review

## 1.4 Không confirm_good sớm
Review chỉ được chuyển sang `confirmed_good` nếu qua:
- `can_confirm_good(...)`
- đủ `min_close_trades_*`
- đủ `min_elapsed_minutes_*`

## 1.5 Rollback phải ghi dấu rõ ràng
Khi rollback:
- revert runtime override
- update status = `rolled_back`
- ghi `outcome_review`
- log sự kiện `gate_tuning_rollback`

---

# 2. Scope phase 3

## 2.1 Chỉ paper
Engine phase 3 mặc định chỉ chạy khi config xác nhận:
- `enabled = true`
- `paper_only = true`
- môi trường hiện tại là paper

Nếu live hoặc config không bật -> engine không apply, chỉ ops summary.

## 2.2 Gate scope hẹp
Chỉ được apply cho các gate trong whitelist từ config.

## 2.3 Liquidity scope hẹp
Chỉ cho apply nếu gate đó đang ảnh hưởng các symbol thuộc top liquidity theo rule config:
- volume_24h min
- allow list
- block list

## 2.4 Giới hạn apply
Phải tôn trọng:
- max concurrent applies
- max applies per 24h
- cooldown giữa hai apply trên cùng gate

---

# 3. Kiến trúc module

## Dùng lại các module đã có
- `gate_tuning_engine.py`
- `gate_tuning_store.py`
- `gate_tuning_lifecycle.py`
- `gate_tuning_phase3_config.py`
- `gate_tuning_phase3_validate.py`
- `runtime_override_store.py`
- `anti_freeze` / `decision_log` / `tier_outcome_metrics` helpers hiện hữu

## Module mới cần tạo
- `core/observability/gate_tuning_phase3_apply_runner.py`
- `core/observability/gate_tuning_phase3_review_runner.py`
- `core/observability/gate_tuning_phase3_rollback.py`
- `core/observability/gate_tuning_phase3_baseline.py`
- `core/observability/gate_tuning_phase3_metrics.py`

## Script mới
- `scripts/run_gate_tuning_phase3_once.py`
- `scripts/report_gate_tuning_phase3_reviews.py`

---

# 4. Store record contract

Mỗi proposal row trong `storage/gate_tuning_store.json` phải có tối thiểu:

```json
{
  "proposal_id": "uuid",
  "created_at": "...",
  "status": "proposed",
  "gate_code": "ENTRY_LOW_VOLUME_SPIKE",
  "proposal_type": "threshold_relax",
  "current_mode": "soft",
  "current_penalty": 0.06,
  "current_threshold": 1.30,
  "proposed_value": 1.05,
  "proposal_confidence": "medium",
  "score_components": {
    "block_share": 0.42,
    "stale_candidate_pressure": 0.80,
    "missed_opportunity_score": 0.61,
    "protective_value": 0.18
  },
  "sample_size": 31,
  "followup_coverage": 0.52,
  "application": null,
  "baseline_at_apply": null,
  "outcome_review": null
}
```

Khi apply:
- `application` phải được điền
- `baseline_at_apply` phải được điền ngay trước apply

Khi review:
- `outcome_review` phải được điền

---

# 5. Apply runner

## 5.1 Mục tiêu
Tìm proposal eligible, validate, snapshot baseline, apply runtime override, chuyển trạng thái sang `applied`.

## 5.2 Điều kiện chọn proposal eligible
Một proposal chỉ eligible nếu thỏa tất cả:
- `proposal_effective_status(row) == "proposed"`
- gate nằm trong whitelist
- action thuộc `allowed_single_actions`
- confidence đủ ngưỡng config
- chưa vượt `max_concurrent_applies`
- chưa vượt `max_applies_per_24h`
- gate không đang có proposal `applied` khác chưa review xong
- proposal không vi phạm liquidity scope
- qua `validate_conservative_apply_actions(...)`

## 5.3 Apply order
Nếu nhiều proposal eligible, ưu tiên theo:
1. overblocking_score cao hơn
2. confidence cao hơn
3. sample size cao hơn
4. proposal mới hơn

## 5.4 Baseline snapshot
Ngay trước apply, gọi helper baseline để chụp:
- `captured_at`
- `baseline_window_hours`
- throughput baseline:
  - raw candidates
  - signals fired
  - opened
  - soft blocked
  - hard blocked
- quality baseline:
  - fast stopout rate
  - avg R
  - avg PnL/trade
- note nếu metric nào thiếu

Nếu baseline thiếu metric bắt buộc theo config -> không apply.

## 5.5 Runtime override apply
Apply runner chỉ được ghi runtime override tạm thời, không sửa config gốc.

Ví dụ:
```json
{
  "gate_code": "ENTRY_LOW_VOLUME_SPIKE",
  "proposal_id": "...",
  "override_type": "threshold_relax",
  "previous_value": 1.30,
  "new_value": 1.05,
  "applied_at": "...",
  "expires_at": "...",
  "scope": "paper_only"
}
```

## 5.6 Ghi application
Khi apply thành công, set:

```json
"application": {
  "applied_at": "...",
  "expires_at": "...",
  "runtime_override_ref": "...",
  "applied_by": "gate_tuning_phase3_apply_runner",
  "paper_only": true,
  "liquidity_scope_summary": "top_liquidity_only",
  "baseline_window_hours": 24
}
```

và chuyển status:
- `proposed -> applied`

## 5.7 Decision log event
Ghi event tối giản:
- `gate_tuning_applied`

Payload nên có:
- proposal_id
- gate_code
- proposal_type
- old_value
- new_value
- expires_at
- confidence
- score_components summary

---

# 6. Baseline helper

## 6.1 Module
- `gate_tuning_phase3_baseline.py`

## 6.2 Trách nhiệm
- lấy baseline theo config
- validate đủ metrics bắt buộc
- trả object thống nhất để ghi vào store

## 6.3 Output gợi ý

```json
{
  "captured_at": "...",
  "baseline_window_hours": 24,
  "metrics": {
    "raw_candidates_avg": 3.2,
    "signals_fired_avg": 0.9,
    "opened_avg": 0.4,
    "soft_blocked_avg": 1.8,
    "hard_blocked_avg": 0.6,
    "fast_stopout_rate": 0.41,
    "avg_realized_r": 0.08,
    "avg_pnl_per_trade": 0.62
  },
  "missing_metrics": [],
  "note": null
}
```

---

# 7. Review runner

## 7.1 Mục tiêu
Tìm proposal đang `applied` đã đến thời điểm review, tính outcome delta so với baseline, rồi chuyển trạng thái phù hợp.

## 7.2 Proposal cần review nếu
- `proposal_effective_status(row) == "applied"`
- đã quá `application.expires_at` hoặc đến `review_after_minutes`
- chưa có `outcome_review_completed(...)`

## 7.3 Metrics post-window
Review runner phải đo trong cửa sổ sau apply:
- throughput metrics
- fast stopout rate
- avg R
- avg PnL/trade
- close trade count
- elapsed minutes since apply

## 7.4 Outcome delta
Tính delta so với baseline:
- throughput_gain
- fast_stopout_delta_pct
- avg_r_delta
- avg_pnl_delta

Ví dụ:

```json
{
  "post_window": {
    "started_at": "...",
    "ended_at": "...",
    "elapsed_minutes": 95,
    "close_trade_count": 7,
    "metrics": {
      "raw_candidates_avg": 3.4,
      "signals_fired_avg": 1.4,
      "opened_avg": 0.8,
      "fast_stopout_rate": 0.47,
      "avg_realized_r": 0.04,
      "avg_pnl_per_trade": -0.31
    }
  },
  "delta": {
    "signals_fired_avg": 0.5,
    "opened_avg": 0.4,
    "fast_stopout_rate_pct": 0.06,
    "avg_realized_r": -0.04,
    "avg_pnl_per_trade": -0.93
  }
}
```

## 7.5 Review decisions
Review runner chỉ được chọn một trong các kết quả:
- `confirmed_good`
- `confirmed_bad`
- `rolled_back`
- `expired`
- hoặc giữ `applied` nếu chưa đủ điều kiện review hoàn chỉnh

### confirmed_good
Chỉ khi:
- `can_confirm_good(...) == True`
- throughput cải thiện hoặc ít nhất không xấu
- không vi phạm rollback rules
- đủ close trades và elapsed time

### confirmed_bad
Khi:
- đủ dữ liệu review
- chưa tới mức rollback cứng, nhưng outcome rõ ràng xấu / không đáng tiếp tục
- override có thể đã hết TTL tự nhiên

### rolled_back
Khi:
- vi phạm `rollback_rules`
- hoặc quality risk bị đẩy lên high theo rule

### expired
Khi:
- TTL hết
- dữ liệu review không đủ để confirm/rollback
- override đã hết hiệu lực

## 7.6 Ghi outcome_review

```json
"outcome_review": {
  "reviewed_at": "...",
  "review_window_minutes": 95,
  "close_trade_count": 7,
  "post_window": {...},
  "delta": {...},
  "decision": "rolled_back",
  "decision_reason": "fast_stopout_rate exceeded rollback threshold",
  "review_completed": true
}
```

---

# 8. Rollback writer

## 8.1 Mục tiêu
Khi review kết luận rollback, thực hiện revert runtime override và cập nhật lifecycle.

## 8.2 Trách nhiệm
- tìm runtime override ref từ `application`
- revert đúng override đó
- ghi status `rolled_back`
- cập nhật `outcome_review.decision`
- log `gate_tuning_rollback`

## 8.3 Rollback decision log event
Payload nên có:
- proposal_id
- gate_code
- proposal_type
- rollback_reason
- baseline summary
- post-window delta summary

## 8.4 Không rollback mù
Nếu runtime override không còn tồn tại do TTL đã hết tự nhiên:
- vẫn có thể set `rolled_back` nếu outcome xấu rõ
- nhưng phải ghi note rằng override đã expired trước khi revert write xảy ra

---

# 9. Metrics helper cho review

## 9.1 Module
- `gate_tuning_phase3_metrics.py`

## 9.2 Trách nhiệm
Tạo helper chuẩn để đo các metric dùng cho:
- baseline_at_apply
- outcome_review post-window

## 9.3 Chỉ số bắt buộc
- raw candidates average
- signals fired average
- opened average
- soft blocked average
- hard blocked average
- fast stopout rate
- avg realized R
- avg pnl/trade
- close trade count

## 9.4 Scope của metrics
Ưu tiên đo trên:
- paper portfolio đang chạy
- cửa sổ review của hệ thống
- có thể global cho bot hoặc theo gate scope nếu sau này muốn tinh hơn

Phase 3 đầu tiên nên giữ global để đơn giản.

---

# 10. Ops summary

## 10.1 Nguồn hiển thị
Chỉ dùng:
- `ops_summary_from_proposals(...)`
- hoặc script `report_gate_tuning_ops.py`

Không tự đếm thủ công ở dashboard theo logic riêng.

## 10.2 Các khối tối thiểu
- `active_applies`
- `pending_review`
- `recent_rolled_back`
- `recent_confirmed_good`

## 10.3 Mỗi dòng tóm tắt nên có
- proposal_id rút gọn
- gate_code
- proposal_type
- proposed_value
- status
- applied_at / reviewed_at
- confidence
- short reason

---

# 11. Script runner

## 11.1 run_gate_tuning_phase3_once.py
Script này chạy tuần tự:
1. load config
2. run apply runner
3. run review runner
4. nếu cần, run rollback writer
5. print ops summary JSON

### CLI gợi ý
- `--apply-only`
- `--review-only`
- `--json`
- `--dry-run`

## 11.2 report_gate_tuning_phase3_reviews.py
In ra các proposal gần đây với:
- status
- confidence
- baseline summary ngắn
- delta summary ngắn
- decision_reason

---

# 12. Pseudocode end-to-end

```python
def run_gate_tuning_phase3_once(now_utc=None, dry_run=False):
    cfg = load_gate_tuning_phase3_config()
    if not cfg.enabled:
        return ops_summary_from_proposals(load_store_rows())

    proposals = load_store_rows()

    if cfg.paper_only and not is_paper_environment():
        return ops_summary_from_proposals(proposals)

    apply_result = run_phase3_apply_runner(cfg, proposals, dry_run=dry_run)
    proposals = reload_store_rows()

    review_result = run_phase3_review_runner(cfg, proposals, dry_run=dry_run)
    proposals = reload_store_rows()

    summary = ops_summary_from_proposals(proposals)
    return {
        "apply_result": apply_result,
        "review_result": review_result,
        "ops_summary": summary,
    }
```

---

# 13. Apply runner pseudocode

```python
def run_phase3_apply_runner(cfg, proposals, dry_run=False):
    candidates = [row for row in proposals if proposal_effective_status(row) == "proposed"]
    candidates = filter_whitelist_and_scope(candidates, cfg)
    candidates = filter_by_confidence_and_limits(candidates, cfg, proposals)
    candidates = sorted(candidates, key=apply_priority_key, reverse=True)

    applied = []
    skipped = []

    for row in candidates:
        if not validate_conservative_apply_actions(row, cfg):
            skipped.append(reason("invalid_action", row))
            continue
        if not can_transition(row["status"], "applied"):
            skipped.append(reason("invalid_transition", row))
            continue

        baseline = capture_phase3_baseline(cfg, row)
        if not validate_baseline_at_apply(baseline, cfg):
            skipped.append(reason("baseline_missing", row))
            continue

        if dry_run:
            applied.append(preview_apply(row, baseline))
            continue

        override_ref = apply_runtime_override_for_proposal(row, cfg)
        update_row_to_applied(row, baseline, override_ref, cfg)
        log_gate_tuning_applied(row, baseline, override_ref)
        applied.append(row["proposal_id"])
        break  # bảo thủ: 1 apply mỗi vòng

    return {"applied": applied, "skipped": skipped}
```

---

# 14. Review runner pseudocode

```python
def run_phase3_review_runner(cfg, proposals, dry_run=False):
    rows = [row for row in proposals if proposal_effective_status(row) == "applied"]
    rows = [row for row in rows if is_pending_review(row, now_utc())]

    reviewed = []

    for row in rows:
        post_metrics = capture_post_apply_metrics(cfg, row)
        review = build_outcome_review(row, post_metrics, cfg)

        if should_rollback(row, review, cfg):
            if not dry_run:
                rollback_runtime_override(row)
                set_status(row, "rolled_back")
                write_outcome_review(row, review, decision="rolled_back")
                log_gate_tuning_rollback(row, review)
            reviewed.append((row["proposal_id"], "rolled_back"))
            continue

        if can_confirm_good(row, review, cfg):
            if not dry_run:
                set_status(row, "confirmed_good")
                write_outcome_review(row, review, decision="confirmed_good")
            reviewed.append((row["proposal_id"], "confirmed_good"))
            continue

        if review_complete_but_bad(row, review, cfg):
            if not dry_run:
                set_status(row, "confirmed_bad")
                write_outcome_review(row, review, decision="confirmed_bad")
            reviewed.append((row["proposal_id"], "confirmed_bad"))
            continue

        if ttl_expired_without_clear_outcome(row, review):
            if not dry_run:
                set_status(row, "expired")
                write_outcome_review(row, review, decision="expired")
            reviewed.append((row["proposal_id"], "expired"))
            continue

    return {"reviewed": reviewed}
```

---

# 15. Decision log event names

Chuẩn hóa các event sau:
- `gate_tuning_applied`
- `gate_tuning_review_completed`
- `gate_tuning_rollback`

Optional:
- `gate_tuning_confirmed_good`
- `gate_tuning_confirmed_bad`
- `gate_tuning_expired`

Nếu không muốn nhiều event name, có thể dùng `gate_tuning_review_completed` + `decision` trong payload.

---

# 16. Dashboard / ops UI tối giản

Chỉ thêm vào block Gate Tuning phase 3:
- active applies count
- pending review count
- recent rolled back (3 dòng)
- recent confirmed good (3 dòng)

Không hiển thị baseline/post-window JSON dài trên dashboard chính.
Các chi tiết đó để script hoặc expander phụ.

---

# 17. Acceptance criteria

Engine phase 3 đạt nếu:
1. Chỉ apply proposal hợp lệ, đúng whitelist, đúng action, đúng scope paper.
2. Mỗi apply đều có `application` + `baseline_at_apply` đầy đủ.
3. Review runner chỉ confirm_good khi qua `can_confirm_good()`.
4. Rollback ghi đúng lifecycle, revert override, và có decision log event.
5. Ops summary dùng chung lifecycle helper, không tự suy diễn trạng thái.
6. Mỗi vòng chỉ apply tối đa 1 proposal, đúng tinh thần bảo thủ.

---

# 18. Thứ tự implement khuyến nghị cho Cursor

## Bước 1
Tạo `gate_tuning_phase3_baseline.py` và `gate_tuning_phase3_metrics.py`.

## Bước 2
Tạo `gate_tuning_phase3_apply_runner.py`.

## Bước 3
Tạo `gate_tuning_phase3_review_runner.py`.

## Bước 4
Tạo `gate_tuning_phase3_rollback.py` và event logging.

## Bước 5
Tạo script `run_gate_tuning_phase3_once.py` + dashboard ops summary tối giản.

---

# 19. Kết luận

Phase 3 engine không phải để bot tự sửa hàng loạt.

Mà để bot:
- thử một tuning nhỏ
- đo có tốt hơn không
- rollback nếu xấu
- tích lũy bằng chứng thực nghiệm cho gate tuning

Đây là bước chuyển từ hệ thống “đề xuất thông minh” sang hệ thống “tự thí nghiệm có kiểm soát”.

