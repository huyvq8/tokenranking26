# Gate tuning Phase 3 — Apply runner (contract)

Tài liệu khóa hợp đồng **apply runner** trước khi gắn worker. Code: `core/observability/gate_tuning_phase3_apply_runner.py`.

**Không** gọi từ `cycle.py` cho tới khi `scripts/run_gate_tuning_phase3_once.py` dry-run ổn.

---

## 1. Mục tiêu

Một lần chạy apply runner:

1. Chọn **tối đa một** proposal `proposed` đủ điều kiện.
2. (Sau này) chụp **baseline** đủ metric + window.
3. (Sau này) ghi **runtime override** (TTL).
4. Cập nhật store: `status`: `proposed` → `applied`, ghi `application` + `baseline_at_apply`.

Skeleton hiện tại: **dry-run mặc định** — không ghi store, không ghi override thật; trả về báo cáo cấu trúc để test.

---

## 2. Input / output contract

### 2.1 Entry point

```text
run_apply_once(
  *,
  dry_run: bool = True,
  proposal_id: str | None = None,
  db_session: Any | None = None,
  portfolio_name: str = "Paper Portfolio",
) -> dict[str, Any]
```

| Tham số | Ý nghĩa |
|---------|---------|
| `dry_run` | `True`: không `save_store`, không ghi file override. `False`: chỉ khi `phase3.enabled` và baseline validate OK. |
| `proposal_id` | Nếu set: chỉ xét proposal đó (vẫn phải eligible). `None`: tự chọn một proposal tốt nhất theo score. |
| `db_session` | SQLAlchemy session tùy chọn để baseline thật; `None` → baseline stub (dry-run / thiếu DB). |
| `portfolio_name` | Portfolio cho metric baseline. |

### 2.2 Output (`ApplyRunnerResult`)

Các key bắt buộc (ổn định cho script / test):

| Key | Kiểu | Ý nghĩa |
|-----|------|---------|
| `ok` | bool | `True` nếu runner hoàn tất không lỗi fatal (có thể `would_apply=False`). |
| `dry_run` | bool | Echo input. |
| `phase3_enabled` | bool | `load_gate_tuning_phase3_config()["enabled"]`. |
| `skipped_reason` | str \| null | Vd. `phase3_disabled`, `no_eligible_proposal`, `max_concurrent_applied`. |
| `selected_proposal_id` | str \| null | Proposal chọn (nếu có). |
| `eligibility` | dict | `checks`: list `{code, ok, detail}` |
| `intended_actions` | list[str] | Một phần tử nếu conservative (map từ `proposal_type`). |
| `conservative_ok` | bool | `validate_conservative_apply_actions`. |
| `conservative_error` | str | Rỗng nếu ok. |
| `baseline_at_apply` | dict \| null | Snapshot (stub hoặc thật). |
| `baseline_validation_ok` | bool | `validate_baseline_at_apply`. |
| `baseline_validation_error` | str | |
| `runtime_override` | dict \| null | Skeleton: `ref`, `would_write`; live sau này. |
| `lifecycle_ok` | bool | `can_transition(proposed, applied)`. |
| `store_updated` | bool | `True` chỉ khi không dry-run và patch thành công. |
| `errors` | list[str] | Lỗi tổng hợp (human-readable). |

---

## 3. Chọn proposal eligible

Thứ tự ưu tiên:

1. `proposal_effective_status(row) == "proposed"`.
2. `gate_code` ∈ `apply_scope.auto_apply_allowed_gates`.
3. Số proposal `status == "applied"` < `apply_scope.max_concurrent_applied_tunings`.
4. `phase3.enabled == true` **hoặc** dry-run vẫn **chọn** candidate nhưng `store_updated` luôn false và ghi `note: phase3_disabled` trong output.

Chọn proposal khi không có `proposal_id`:

- Lọc eligible, sort theo `float(overblocking_score or 0)` giảm dần, lấy phần tử đầu.

Khi có `proposal_id`:

- Phải trùng id và pass toàn bộ check; không thì `skipped_reason` + `eligibility` chi tiết.

---

## 4. Baseline

- **Không** dùng snapshot “gần gần”: `captured_at` = thời điểm ngay trước apply (UTC ISO).
- `baseline_window_hours` từ `config.baseline.baseline_window_hours`.
- `metrics` phải có đủ `required_metrics`.

**Skeleton (db_session is None):**

- Vẫn set `captured_at` + `baseline_window_hours` + `portfolio`, nhưng `metrics` có giá trị `null` và `_stub: true`.
- `validate_baseline_at_apply` → **fail** (đúng — buộc baseline thật trước live).

**Live (sau này, db_session có):**

- Implement `capture_baseline_metrics(...)` (throughput từ log/DB, fast stopout + R + pnl từ closes) — ngoài phạm vi skeleton; runner gọi hook khi có.

---

## 5. Runtime override

**Skeleton:** không ghi file production. Trả `runtime_override: { "ref": "not_implemented", "note": "..." }`.

**Live (sau này):**

- Một file store riêng hoặc mở rộng `runtime_override_store` có version + entry theo `gate_code` + TTL.
- `application.runtime_override_ref` trỏ tới key đó.
- `application.expires_at` = `applied_at` + `ttl_minutes`.

---

## 6. Cập nhật store `proposed` → `applied`

Chỉ khi:

- `dry_run == false`
- `phase3_enabled`
- `conservative_ok` và `baseline_validation_ok` và `lifecycle_ok`
- `can_transition("proposed", "applied")`

Patch (merge qua `update_proposal_by_id`):

```json
{
  "status": "applied",
  "application": {
    "applied_at": "<iso>",
    "expires_at": "<iso>",
    "ttl_minutes": 90,
    "runtime_override_ref": "<ref>",
    "scope": { "execution_mode": "paper", "gate_code": "..." },
    "action_types": ["penalty_delta"]
  },
  "baseline_at_apply": { ... }
}
```

---

## 7. Dry-run behavior

| | dry_run=true | dry_run=false |
|--|--------------|----------------|
| Ghi store | Không | Có (nếu mọi validate pass) |
| Ghi override | Không | Sau khi implement |
| Chọn candidate | Có (để debug) | Có |
| Baseline stub | Có nếu không DB | Cần DB + metric đủ |

---

## 8. Error handling

- Mọi exception trong runner → `ok: false`, `errors: [str(exc)]`, không partial write store (transactional intent: chỉ `save_store` một lần cuối).
- `phase3_disabled` + dry-run: không raise; trả `skipped_reason`.
- `proposal_id_not_found`: `ok: true`, `skipped_reason`, eligibility failed.

---

## 9. Test cases (tối thiểu)

1. **Dry-run + disabled:** `enabled=false` → `store_updated=false`, không crash.
2. **Không proposal proposed:** `skipped_reason=no_eligible_proposal`.
3. **Concurrent applied:** đã có `applied` đủ `max_concurrent` → skip apply.
4. **Conservative fail:** mock proposal với hai action → `conservative_ok=false`.
5. **Baseline stub:** không db → `baseline_validation_ok=false`.
6. **Live path mock:** `dry_run=false`, `enabled=true`, baseline dict hợp lệ giả lập, monkeypatch `update_proposal_by_id` → verify patch chứa `applied`.

---

## 10. Script (độc lập)

- `scripts/run_gate_tuning_phase3_once.py` — `--apply` / `--review` / `--rollback-id` / `--live` (mặc định dry-run).

---

## 11. Liên kết

- Prep tổng: `gate_tuning_phase_3_prep.md`
- Lifecycle: `gate_tuning_lifecycle.py`
- Validate: `gate_tuning_phase3_validate.py`
- Config: `gate_tuning_phase3_config.py`
- Store: `update_proposal_by_id` trong `gate_tuning_store.py`
