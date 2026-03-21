# MR v2: Decision → Profit Optimization System

## 1. Mục tiêu

Nâng Mean Reversion từ hệ **decision-grade** (đánh giá reject có đúng hay không) lên hệ **profit-grade / capital-grade**:

- Không chỉ trả lời: `reject này đúng hay sai?`
- Mà phải trả lời: `nếu không reject thì trade đó có tạo kỳ vọng lợi nhuận dương không?`
- Và cuối cùng: `nếu triển khai thật với sizing thật, tác động lên equity / drawdown / portfolio là gì?`

MR v2 phải trở thành một lớp tối ưu hóa lợi nhuận có kiểm soát, dùng dữ liệu forward replay + decision logs + outcome audit để:

1. Đo **expected value** của từng loại reject / filter.
2. Phân biệt **filter bảo vệ tốt** với **filter quá chặt làm mất winner**.
3. Ưu tiên tối ưu theo **capital impact** chứ không chỉ theo count.
4. Tạo khuyến nghị governance rõ ràng: `keep / loosen / tighten / disable / promote_to_live`.
5. Mở đường cho adaptive thresholds nhưng vẫn có guardrails paper-first.

---

## 1.1. Trạng thái triển khai (decision-grade layer — đã ship)

Lớp **MR decision-grade analytics** (giữa “chỉ đếm reject” và MR v2 đầy đủ) đã có trong codebase. Đây là baseline để MR v2 bổ sung EV, capital weighting và threshold scan.

| Thành phần | File / entrypoint | Ghi chú |
|------------|-------------------|---------|
| Reject scorecard | `core/observability/mr_decision_scorecard.py` → `build_mr_decision_scorecard` | Theo `reject_type`: `count_24h` / `count_7d`, rates replay (`good_reject`, `missed_winner`, `ambiguous`, `neither`), `avg_bars_to_outcome`, `sample_size_note`; bucket planned R chỉ cho `CANDIDATE_LOW_PLANNED_R`; breakdown regime + near-miss theo regime; `highlights` (`likely_too_strict_*`, `protective_filter_low_r`) |
| Forward replay chi tiết | `core/observability/mr_forward_replay.py` | `classify_forward_path_long_detail`: `outcome_type` (tp/sl/ambiguous/timeout), `realized_r_multiple` / `realized_r_conservative`, MFE/MAE theo R, `seconds_to_outcome`; `replay_mr_reject_row_detail` kèm các field này + regime / planned R |
| EV summary (Phase 1) | `core/observability/mr_ev_engine.py` → `build_mr_ev_summary` | Trong scorecard → `ev_summary` (strict / conservative; by reject_type / bucket / regime). |
| Capital impact (Phase 2 — ưu tiên 1) | `core/observability/mr_capital_impact.py` + `core/risk/mr_reject_sizing_snapshot.py` | Scorecard → `capital_impact_summary`: `expected_equity_impact_if_taken` ≈ mean(R × `risk_fraction_if_taken`). Snapshot ghi tại reject MR long: `MR_NO_REVERSAL_CONFIRMATION`, `CANDIDATE_LOW_PLANNED_R` (`cycle.py`). Log cũ không có snapshot → thiếu sizing trong bảng. |
| Payload snapshot helper | `core/observability/mr_reject_payload.py` | `capital_snapshot_from_payload` (tránh vòng import với replay). |
| Governance experiment (v1) | `core/risk/mr_experiment_governance.py` → `build_mr_experiment_governance` | `experiment_active`, `paper_only_guard_respected`, `effective_overrides_when_active`, **`promote_recommendation`: `keep` / `test_more` / `reject`** — *chưa* có bộ action `loosen` / `tighten` / `promote_to_live` đầy đủ của §5.7 |
| Sự kiện MOVE_SL | `core/orchestration/cycle.py` (trước `update_position_sl_tp`); `core/observability/decision_log_events.py` | Payload: `position_id`, `trade_id`, old/new SL, `price_at_move`, `tp_distance_progress_pct`, `reason` / `reason_code=MOVE_SL` |
| Profit audit (partial move_sl) | `core/analytics/mr_profit_audit.py` → `mr_closed_trades_audit` | `%` lệnh có lần kéo SL đầu về gần BE **trước 50%** đường entry→TP (long); `avg_seconds_entry_to_first_sl_move`; *chưa* có đủ chỉ số §5.5 (`pct_be_then_tp`, `winner_kill_rate_after_early_be`, …) |
| Dashboard | `apps/dashboard/app.py` — *MR filter — decision-grade analytics* | Scorecard, EV, **capital impact**, bucket, regime, governance, near-miss |
| CLI | `scripts/report_mr_analysis.py` | `--scorecard`, `--ev`, `--capital-impact`, … |

**Test:** `tests/test_mr_decision_scorecard.py`, `tests/test_mr_forward_replay.py`, `tests/test_mr_ev_engine.py`, `tests/test_mr_capital_impact.py`, `tests/test_mr_reject_sizing_snapshot.py`.

Phần còn lại của tài liệu (từ §2 trở đi) mô tả **khoảng trống tới MR v2** và thiết kế mục tiêu, không mô tả toàn bộ như đã implement.

---

## 2. Khoảng trống so với MR v2 (profit-grade)

So với mục tiêu MR v2 ở §1, **sau decision-grade layer** vẫn thiếu các câu trả lời cốt lõi sau:

### 2.1. EV layer (Phase 1 đã có baseline)

Đã có `expected_r_if_taken` (strict / conservative), MFE/MAE trung bình trên replay, `ev_summary` trong scorecard (§1.1).

Vẫn thiếu so với MR v2 đầy đủ:
- **EV có trọng số vốn** và tác động equity (§5.3)
- Phân tầng sâu hơn: winner miss là “lớn” hay noise (dùng MFE distribution / tail, chưa có dashboard riêng)
- So sánh filter theo **edge thực** ngoài mean R đơn thuần

### 2.2. Thiếu capital weighting

Mọi reject đang gần như được nhìn ngang nhau.

Trong thực tế cần biết:
- trade này nếu được mở sẽ dùng bao nhiêu notional?
- sizing sau guardrail là bao nhiêu % equity?
- EV quy đổi ra tác động equity là bao nhiêu?

### 2.3. Thiếu post-action outcome tracking

Đã log `move_sl` nhưng chưa đủ để biết:
- move SL sớm có giết winner không?
- bao nhiêu lệnh sau BE vẫn chạy TP?
- bao nhiêu lệnh đáng lẽ giữ rộng hơn thì EV tốt hơn?

### 2.4. Thiếu threshold optimization loop

Hiện governance mới chủ yếu đưa ra nhận xét định tính / bán định lượng.

MR v2 phải tiến thêm một bước:
- xác định filter nào nên loosen / tighten
- nêu mức chỉnh threshold đề xuất
- kèm evidence theo bucket / regime / capital impact

---

## 3. Triết lý thiết kế

MR v2 phải tuân thủ các nguyên tắc:

### 3.1. Profit first, not count first

Không tối ưu theo số lượng reject đúng/sai đơn thuần.
Tối ưu theo:
- expected R
- expected equity impact
- drawdown protection
- stability across regimes

### 3.2. Paper-first governance

Mọi threshold mới:
- phải được chứng minh bằng replay + sample tối thiểu
- chỉ auto-apply ở paper / experiment mode trước
- live phải có explicit promotion criteria

### 3.3. Decision evidence must be inspectable

Mọi khuyến nghị của governance phải truy được tới:
- scorecard
- replay bucket
- regime breakdown
- representative rows
- threshold sensitivity result

### 3.4. No silent optimization

Không được âm thầm thay threshold mà không log:
- old threshold
- new threshold
- reason
- evidence snapshot
- runtime scope

---

## 4. Kiến trúc tổng thể MR v2

```text
MR candidate/reject logs
        │
        ├── decision scorecard (v1 shipped — mr_decision_scorecard)
        │
        ├── forward replay detail (extended — shipped baseline; thêm MFE/MAE/realized R theo §5.1)
        │        ├── TP/SL/ambiguous
        │        ├── realized_r_multiple
        │        ├── MFE / MAE
        │        └── time-to-outcome
        │
        ├── EV engine (new)
        │        ├── expected_r_if_taken
        │        ├── expected_equity_impact
        │        ├── bucket/regime EV
        │        └── threshold sensitivity
        │
        ├── action outcome audit (new)
        │        ├── move_sl outcome
        │        ├── BE-then-TP / BE-then-SL
        │        └── profit-preservation vs winner-killing
        │
        ├── governance engine v2
        │        ├── keep
        │        ├── loosen
        │        ├── tighten
        │        ├── disable
        │        └── promote_to_live
        │
        └── dashboard / CLI / journal / learning exports
```

---

## 5. Phạm vi functional modules

## 5.1. Replay outcome extension

### Mục tiêu
Mở rộng replay từ phân loại nhị phân sang outcome định lượng.

### File đề xuất
- `core/observability/mr_forward_replay.py` (extend)
- `core/analytics/mr_profit_audit.py` (extend)
- `core/observability/mr_ev_metrics.py` (new)

### Bổ sung cho mỗi replay row

```python
realized_r_multiple: float | None
max_favorable_excursion_r: float | None
max_adverse_excursion_r: float | None
bars_to_outcome: int | None
seconds_to_outcome: float | None
outcome_type: Literal[
    "tp", "sl", "ambiguous", "timeout", "no_bars", "no_levels"
]
```

### Quy tắc tính

#### realized_r_multiple
- Nếu TP hit trước SL → `+planned_r_multiple` hoặc realized R dựa trên path details.
- Nếu SL hit trước TP → `-1.0`
- Nếu ambiguous → `None` hoặc conservative realized proxy nếu có rule rõ.
- Nếu timeout → `mark-to-window-close R` hoặc `None` tùy mode phân tích.

#### max_favorable_excursion_r (MFE)
- Lợi nhuận lớn nhất theo R tính từ entry đến high tốt nhất trong window.

#### max_adverse_excursion_r (MAE)
- Adverse excursion lớn nhất theo R tính từ entry đến low xấu nhất trong window.

### Output mục tiêu
Replay phải trả lời được:
- trade bị reject có từng chạy được +0.5R, +1R, +2R không?
- trade thua có bị quét sâu ngay không?
- ambiguous có bias nghiêng về winner hay loser?

---

## 5.2. EV Engine

### Mục tiêu
Biến replay results thành lớp đo lợi nhuận kỳ vọng.

### File mới
- `core/observability/mr_ev_engine.py`

### API đề xuất

```python
def build_mr_ev_summary(
    reject_rows: list[dict],
    replay_rows: list[dict],
    *,
    include_timeout_mark_to_market: bool = False,
    min_sample: int = 8,
) -> dict:
    ...
```

### Chỉ số bắt buộc

Cho toàn bộ sample, theo reject_type, theo bucket, theo regime:

```python
sample_size
win_rate_if_taken
loss_rate_if_taken
ambiguous_rate
avg_realized_r
median_realized_r
expected_r_if_taken
avg_mfe_r
avg_mae_r
positive_excursion_rate_0_5r
positive_excursion_rate_1_0r
```

### Công thức gợi ý

#### expected_r_if_taken

```text
EV = mean(realized_r_multiple over valid replay rows)
```

hoặc nếu dùng class-based conservative EV:

```text
EV = (tp_rate * avg_tp_r) + (sl_rate * -1.0) + (ambiguous_rate * ambiguous_proxy_r)
```

Trong giai đoạn đầu nên dùng 2 bản song song:
- `expected_r_if_taken_strict` → bỏ ambiguous/timeout
- `expected_r_if_taken_conservative` → ambiguous = 0 hoặc negative proxy nhẹ

### Kết quả cần có

Ví dụ:

```json
{
  "reject_type": "CANDIDATE_LOW_PLANNED_R",
  "sample_size": 41,
  "win_rate_if_taken": 0.39,
  "expected_r_if_taken": 0.18,
  "avg_mfe_r": 1.12,
  "avg_mae_r": 0.74,
  "assessment": "filter_too_strict_positive_ev"
}
```

---

## 5.3. Capital-weighted EV layer

### Mục tiêu
Không chỉ biết trade có EV dương hay âm, mà còn biết tác động thực lên equity.

### File mới
- `core/observability/mr_capital_impact.py`

### Dữ liệu cần lấy
Từ reject row / candidate row / guardrail snapshot:
- `final_notional_pct_of_equity`
- `risk_efficiency_ratio`
- `stop_distance_pct`
- `planned_r_multiple`
- nếu có: `size_usd`, `equity_at_decision`

### Chỉ số mới

```python
expected_equity_impact
expected_loss_of_rejected_edge
capital_saved_by_good_rejects
avg_notional_pct_if_taken
```

### Công thức gợi ý

```text
expected_equity_impact = expected_r_if_taken * risk_fraction_if_taken
```

hoặc nếu size theo notional và stop:

```text
risk_fraction_if_taken = final_notional_pct_of_equity * stop_distance_pct
```

### Ý nghĩa
Ví dụ:
- Filter A miss EV +0.2R nhưng chỉ ở size rất nhỏ.
- Filter B miss EV +0.08R nhưng ở notional lớn hơn nhiều.

=> B có thể đáng ưu tiên sửa hơn A.

---

## 5.4. Threshold sensitivity analysis

### Mục tiêu
Không chỉ kết luận filter đang chặt/lỏng, mà chỉ ra **mức threshold nào hợp lý hơn**.

### File mới
- `core/analytics/mr_threshold_sensitivity.py`

### Scope đầu tiên

#### A. Planned R threshold sensitivity
Test các ngưỡng:
- 0.70
- 0.80
- 0.90
- 1.00
- 1.10

#### B. Reversal confirmation sensitivity
Test theo từng component threshold:
- `lower_wick_to_body_min`
- `recovery_close_pct_of_range_min`
- `volume_spike_ratio_min`
- `deceleration_ratio_max`

### Output

```python
threshold_value
accepted_count
rejected_count
expected_r_of_newly_admitted
expected_equity_impact_of_newly_admitted
good_reject_rate_remaining
missed_winner_rate_remaining
```

### Governance value
Cho phép engine nói:
- “giảm planned R min từ 1.00 xuống 0.90 trong risk_off paper bucket”
- “giữ reversal strict ở high_momentum nhưng nới ở balanced”

---

## 5.5. Move SL outcome audit

### Mục tiêu
Biến `move_sl` từ telemetry thành lớp đánh giá chất lượng bảo toàn lợi nhuận.

### Extend file
- `core/analytics/mr_profit_audit.py`
- có thể thêm `core/observability/move_sl_outcome_audit.py`

### Chỉ số bắt buộc

```python
pct_first_move_to_be_before_25pct_path
pct_first_move_to_be_before_50pct_path
pct_be_then_tp
pct_be_then_flat
pct_be_then_stopped_before_tp
avg_r_after_first_move_sl
median_r_after_first_move_sl
winner_kill_rate_after_early_be
profit_protection_rate
```

### Định nghĩa gợi ý

#### pct_be_then_tp
Tỉ lệ lệnh mà sau khi SL được move về BE / near-BE thì cuối cùng vẫn chạm TP.

#### winner_kill_rate_after_early_be
Tỉ lệ lệnh bị stop ở BE sớm nhưng sau đó path tiếp tục đạt ít nhất +1R nếu giữ SL cũ / SL rộng hơn.

### Giá trị sử dụng
Giúp trả lời:
- đang bảo toàn lợi nhuận tốt?
- hay đang move SL quá sớm khiến MR không thở được?

---

## 5.6. Regime + transition intelligence

### Mục tiêu
Không chỉ tách theo regime tĩnh, mà còn xem context chuyển pha.

### File mới
- `core/analytics/mr_regime_transition.py`

### Dữ liệu mới cần log hoặc suy ra
- `regime_at_decision`
- `regime_after_n_bars`
- `regime_transition_type`

### Các loại transition

```python
risk_off_to_balanced
balanced_to_high_momentum
high_momentum_to_balanced
balanced_to_risk_off
unknown
stable_same_regime
```

### Chỉ số

```python
reject_count
missed_winner_rate
expected_r_if_taken
avg_mfe_r
```

### Ý nghĩa
MR thường fail không phải vì setup xấu, mà vì market vào phase continuation / acceleration.

---

## 5.7. Governance v2

### Mục tiêu
Nâng governance từ nhận xét thử nghiệm lên quyết định vận hành rõ ràng.

### File extend
- `core/risk/mr_experiment_governance.py`

### Đầu vào
- decision scorecard
- EV summary
- capital impact summary
- threshold sensitivity
- move SL outcome audit
- runtime mode (paper/live)

### Output mới

```python
{
  "experiment_active": bool,
  "experiment_applies_runtime": bool,
  "paper_only_guard_respected": bool,
  "action": "keep" | "loosen" | "tighten" | "disable" | "promote_to_live",
  "confidence": "low" | "medium" | "high",
  "effective_overrides_when_active": {...},
  "promote_detail": {...},
  "evidence": {
    "sample_size": ...,
    "expected_r_if_taken": ...,
    "expected_equity_impact": ...,
    "key_regimes": [...],
    "threshold_recommendation": [...]
  }
}
```

### Decision rules gợi ý

#### keep
- sample còn nhỏ
- EV chưa rõ ràng
- kết quả mixed

#### loosen
- missed_winner_rate cao
- expected_r_if_taken dương
- expected_equity_impact dương có ý nghĩa
- damage từ overfilter > benefit good_reject

#### tighten
- good_reject_rate cao
- expected_r_if_taken âm
- newly admitted trades ở sensitivity scan có EV âm

#### disable
- filter gần như không tạo lợi ích
- sample lớn mà edge âm hoặc vô nghĩa

#### promote_to_live
- sample đủ lớn
- qua paper đủ lâu
- EV dương / protective effect ổn định
- không tạo variance xấu đáng kể

### Sample thresholds gợi ý

#### planned R loosen
- `sample_size_valid >= 20`
- `expected_r_if_taken > +0.10`
- `missed_winner_rate >= 0.35`
- `expected_equity_impact > +0.0008`

#### reversal tighten/keep
- `sample_size_valid >= 15`
- `expected_r_if_taken <= 0`
- `good_reject_rate >= 0.55`

> Các ngưỡng trên chỉ là bootstrap; phải cấu hình trong file config riêng.

---

## 6. Data model & schema changes

## 6.1. Decision log payload enrichment

Đảm bảo reject/open/move_sl payload có thể phục vụ EV & capital analysis.

### Với reject events
Bổ sung nếu thiếu:

```python
planned_r_multiple
stop_distance_pct
final_notional_pct_of_equity
risk_efficiency_ratio
entry_price
stop_loss
take_profit
regime
symbol
strategy
candidate_quality
```

### Với open events
Bổ sung / chuẩn hóa:

```python
position_id
trade_id
entry_price
stop_loss
take_profit
planned_r_multiple
size_usd
risk_fraction
regime
symbol
strategy
```

### Với move_sl events
Bổ sung:

```python
move_index
is_break_even_like
distance_from_entry_pct
sl_locked_r
```

---

## 6.2. Optional persisted analytics tables

Nếu hệ phân tích bắt đầu nặng, nên materialize:

### `mr_replay_outcomes`
- id
- source_decision_id
- symbol
- reject_type
- regime
- planned_r_multiple
- outcome_type
- realized_r_multiple
- mfe_r
- mae_r
- bars_to_outcome
- replay_window_hours
- created_at

### `mr_ev_snapshots`
- id
- snapshot_ts
- scope_type (`global`, `reject_type`, `regime`, `bucket`)
- scope_key
- sample_size
- expected_r_if_taken
- expected_equity_impact
- win_rate_if_taken
- avg_mfe_r
- avg_mae_r
- assessment

### `mr_governance_actions`
- id
- snapshot_ts
- runtime_scope
- action
- confidence
- old_thresholds_json
- new_thresholds_json
- evidence_json
- applied_bool
- applied_at

---

## 7. Dashboard upgrade

## 7.1. New sections

### A. EV Summary
Bảng theo reject_type:
- sample
- win_rate_if_taken
- expected_r_if_taken
- expected_equity_impact
- avg_mfe_r
- avg_mae_r
- assessment

### B. Threshold sensitivity
- slider / dropdown threshold
- bảng delta accepted / EV / capital impact

### C. Move SL outcome
- BE too early warnings
- BE-then-TP / BE-then-stop
- winner_kill_rate

### D. Governance v2
- action
- confidence
- paper/live applicability
- suggested threshold change
- evidence highlights

### E. Regime transition heatmap
- rows: transition type
- columns: reject_type / EV / missed winner rate

## 7.2. UX messages

### Warning examples
- `LOW_R filter đang bỏ lỡ edge dương ở balanced regime; cân nhắc loosen từ 1.00 → 0.90 trên paper.`
- `MOVE_SL quá sớm: 31% lệnh bị BE trước 50% đường TP nhưng sau đó vẫn đạt >=1R.`

### Success examples
- `MR_NO_REVERSAL_CONFIRMATION đang bảo vệ tốt: EV nếu lấy các trade bị reject là âm trên cả risk_off và balanced.`

---

## 8. CLI upgrade

## Script
- `scripts/report_mr_analysis.py` (extend)

### Flags mới

```bash
--ev
--ev-include-timeout-mark
--capital-impact
--threshold-scan
--threshold-scan-type planned_r|reversal
--threshold-grid 0.7,0.8,0.9,1.0
--move-sl-audit
--regime-transition
--governance-v2
```

### Output
CLI phải xuất được:
- summary text ngắn cho operator
- JSON chi tiết cho machine consumption
- option xuất markdown report nếu cần

---

## 9. Config đề xuất

### File mới
- `config/mr_profit_optimization.json`

### Nội dung gợi ý

```json
{
  "min_valid_replay_sample_for_ev": 8,
  "min_valid_replay_sample_for_governance": 15,
  "expected_r_positive_threshold": 0.10,
  "expected_r_negative_threshold": -0.05,
  "expected_equity_impact_positive_threshold": 0.0008,
  "loosen_missed_winner_rate_threshold": 0.35,
  "tighten_good_reject_rate_threshold": 0.55,
  "promote_to_live_min_sample": 40,
  "promote_to_live_min_days": 7,
  "winner_kill_rate_warning_threshold": 0.25,
  "timeout_handling_mode": "exclude",
  "ambiguous_handling_mode": "strict_and_conservative_dual"
}
```

---

## 10. API contract gợi ý

## 10.1. EV summary

```python
def build_mr_ev_summary(...) -> dict
```

Output:

```python
{
  "global": {...},
  "by_reject_type": [...],
  "by_planned_r_bucket": [...],
  "by_regime": [...],
  "notes": [...]
}
```

## 10.2. Capital impact

```python
def build_mr_capital_impact_summary(...) -> dict
```

## 10.3. Threshold scan

```python
def scan_mr_threshold_sensitivity(...) -> dict
```

## 10.4. Move SL outcome

```python
def build_move_sl_outcome_audit(...) -> dict
```

## 10.5. Governance v2

```python
def build_mr_governance_v2(
    scorecard: dict,
    ev_summary: dict,
    capital_impact: dict,
    threshold_scan: dict | None,
    move_sl_audit: dict | None,
    *,
    is_live_binance: bool,
    base_thresholds: dict,
) -> dict:
    ...
```

---

## 11. Rollout plan

## Phase 1 — EV foundation

### Mục tiêu
Có thể định lượng lợi nhuận kỳ vọng của các reject.

### Việc làm
1. Extend forward replay outcome fields.
2. Tính `realized_r_multiple`, `MFE`, `MAE`.
3. Build EV summary global + by reject_type + by regime.
4. Dashboard + CLI hiển thị EV.

### Acceptance
- Mỗi reject_type có `expected_r_if_taken`.
- Có dual mode strict vs conservative EV.
- Dashboard hiển thị warning nếu missed winners có EV dương đáng kể.

---

## Phase 2 — Capital & move SL intelligence

### Mục tiêu
Biến EV (Phase 1) thành **quyết định đáng tiền** và kiểm tra **lớp profit** (SL/TP động) không phá edge ở entry.

### Thứ tự bắt buộc trong Phase 2

**Ưu tiên 1 — Capital impact (`mr_capital_impact`)**  
Làm **trước** phần còn lại của Phase 2. Lý do: cùng một `expected_r_if_taken` nhưng size khác nhau thì tác động equity khác hoàn toàn; không có lớp này thì không trả lời được câu §16.3 theo đúng nghĩa “đáng sửa về tiền”.

**Ưu tiên 2 — Move SL outcome audit đầy đủ**  
Sau capital. Lý do: nếu MOVE_SL đang **giết winner**, EV ở lớp entry có thể vẫn “đẹp” trên replay nhưng **profit path thực tế** lại xóa edge; governance chỉ dựa entry-EV sẽ sai hướng.

### Việc làm (theo thứ tự trên)
1. Build capital impact summary (`expected_equity_impact`, …) + enrich payload reject nếu thiếu sizing (§6.1).
2. Build move SL outcome audit đầy đủ (§5.5): BE-too-early, BE-then-TP, `winner_kill_rate_after_early_be`, …
3. Dashboard / CLI / governance **evidence** bắt đầu kéo capital + move_sl_audit (governance v2 đầy đủ vẫn thuộc Phase 3).

### Acceptance
- Có `expected_equity_impact` (hoặc tương đương) theo reject_type / bucket khi đủ dữ liệu sizing.
- Có các chỉ số move SL outcome chính theo §5.5, không chỉ telemetry một phần.

---

## Phase 3 — Threshold optimization

### Điều kiện tiên quyết
Nên bắt đầu khi đã có **EV + capital impact + move SL outcome** (ít nhất ở mức dùng được cho governance). Khi đó mới đủ cơ sở nói **threshold nào chỉnh ở paper** và **khi nào promote live** mà không tách rời thực tế lợi nhuận.

### Mục tiêu
Từ phân tích sang hành động có kiểm soát.

### Việc làm
1. Planned R threshold scan.
2. Reversal component sensitivity.
3. Governance xuất `suggested_threshold_change`.
4. Paper-only auto-overrides optional.

### Acceptance
- Có bảng threshold sensitivity rõ ràng.
- Governance nói được threshold nào nên chỉnh và vì sao.
- Không auto-apply trên live.

---

## Phase 4 — Portfolio-aware MR

### Mục tiêu
MR không tối ưu cục bộ mà tối ưu trong toàn danh mục.

### Việc làm
1. EV by symbol cluster / liquidity tier.
2. Correlation-aware capital budgeting.
3. Portfolio drawdown contribution của MR filters.
4. Cross-strategy comparison with trend/breakout.

### Acceptance
- Có thể trả lời: loosen MR filter có làm xấu portfolio overall không?

---

## 12. Test plan

## 12.1. Unit tests

### EV engine
- replay rows only TP → EV positive đúng
- replay rows only SL → EV negative đúng
- ambiguous excluded / conservative handled đúng
- median/mean/MFE/MAE đúng

### Capital impact
- expected_equity_impact đúng với risk fraction inputs
- missing sizing fields → degrade gracefully

### Move SL audit
- phát hiện BE trước 50% path
- phát hiện BE-then-TP
- phát hiện winner-kill case

### Governance v2
- sample nhỏ → keep
- EV dương mạnh + missed winner cao → loosen
- EV âm + good reject cao → tighten
- live runtime + paper-only rule → không auto-apply

## 12.2. Integration tests

- decision log → replay → EV summary → governance chain hoạt động end-to-end
- dashboard expander render không crash khi thiếu một phần dữ liệu
- CLI flags kết hợp không conflict

## 12.3. Regression tests

- Không phá scorecard v1 hiện có
- Không đổi semantics reject logs cũ
- Legacy replay expander vẫn chạy

---

## 13. Observability & operator safety

### Log events mới
- `MR_EV_SNAPSHOT_BUILT`
- `MR_CAPITAL_IMPACT_BUILT`
- `MR_THRESHOLD_SCAN_COMPLETE`
- `MR_GOVERNANCE_V2_DECISION`
- `MR_MOVE_SL_WINNER_KILL_WARNING`

### Guardrails
- Không promote_to_live khi sample dưới ngưỡng.
- Không auto-loosen trên live.
- Nếu dữ liệu replay thiếu / stale → governance phải downgrade confidence.

### Confidence logic gợi ý
- `low`: n nhỏ, regime coverage thiếu
- `medium`: n vừa, EV rõ nhưng chưa đủ ngày
- `high`: n đủ lớn, multi-regime stable, paper runtime xác nhận

---

## 14. Deliverables cho Cursor

**Đã có (decision-grade):** `mr_decision_scorecard.py`, `mr_experiment_governance.py` (keep/test_more/reject), mở rộng `mr_forward_replay`, `mr_profit_audit` (MOVE_SL + BE-before-50%), logging MOVE_SL trong `cycle.py`, dashboard + CLI `--scorecard`. Các mục dưới đây là **MR v2** còn lại.

## New / updated files

### New
- `core/observability/mr_ev_engine.py`
- `core/observability/mr_capital_impact.py`
- `core/analytics/mr_threshold_sensitivity.py`
- `core/analytics/mr_regime_transition.py`
- `config/mr_profit_optimization.json`
- `tests/test_mr_ev_engine.py`
- `tests/test_mr_capital_impact.py`
- `tests/test_mr_threshold_sensitivity.py`
- `tests/test_move_sl_outcome_audit.py`
- `docs/mr_v2_profit_optimization.md`

### Update
- `core/observability/mr_forward_replay.py`
- `core/analytics/mr_profit_audit.py`
- `core/risk/mr_experiment_governance.py`
- `scripts/report_mr_analysis.py`
- dashboard MR analysis section

---

## 15. Prompt giao cho Cursor

```md
Upgrade hệ MR hiện tại thành “MR v2: Decision → Profit Optimization System”.

Yêu cầu:
1. Giữ nguyên scorecard v1 hiện có, không phá backward compatibility.
2. Mở rộng forward replay để trả thêm realized_r_multiple, MFE/MAE theo R, seconds_to_outcome, outcome_type chuẩn hóa.
3. Tạo EV engine mới tính expected_r_if_taken ở 2 mode: strict và conservative.
4. Tạo capital impact summary dùng final_notional_pct_of_equity + stop_distance_pct hoặc risk_fraction nếu có.
5. Tạo move SL outcome audit để đo BE-too-early / winner-kill rate.
6. Tạo threshold sensitivity scan cho planned R threshold trước; reversal thresholds có thể scaffold phase tiếp theo.
7. Nâng governance từ keep/test_more/reject thành keep/loosen/tighten/disable/promote_to_live, có confidence và evidence snapshot.
8. Dashboard phải hiển thị thêm EV summary, capital impact, move SL outcome, threshold sensitivity, governance v2.
9. CLI scripts/report_mr_analysis.py hỗ trợ flags mới cho EV / capital / move SL / threshold scan / governance v2.
10. Thêm unit tests + integration tests cho toàn bộ chain mới.

Nguyên tắc:
- Profit-first, capital-aware, paper-first.
- Không auto-apply override trên live nếu chưa đủ điều kiện.
- Graceful degradation khi replay data thiếu hoặc stale.
- Ưu tiên code dễ audit, payload rõ ràng, JSON outputs ổn định.
```

---

## 16. Kết quả kỳ vọng cuối cùng

Sau MR v2, hệ phải trả lời được 5 câu hỏi sau một cách rõ ràng:

1. Reject nào đang thực sự bảo vệ hệ thống?
2. Reject nào đang quá chặt và làm mất edge dương?
3. Reject nào ảnh hưởng equity đáng kể nhất nếu sửa?
4. Move SL hiện tại đang bảo toàn lợi nhuận hay giết winner?
5. Threshold nào nên chỉnh ở paper, và khi nào đủ điều kiện promote sang live?

Nếu chưa trả lời được đủ 5 câu này, MR vẫn chưa thật sự đạt mức profit optimization.

### 16.1. Thứ tự triển khai gợi ý (để đạt §16 đúng nghĩa MR v2)

1. **Phase 2 — capital impact trước** (`mr_capital_impact`): biến EV thành “có đáng can thiệp về equity không”.
2. **Phase 2 — move SL outcome audit đầy đủ** sau đó: tránh kết luận sai khi lớp entry ổn nhưng lớp quản lý lệnh phá edge.
3. **Phase 3 — threshold sensitivity + governance v2** sau cùng: chỉ khi đã có EV + capital + move SL outcome thì khuyến nghị threshold / promote live mới bám sát “profit + an toàn rollout”.

### 16.2. Câu chốt thực dụng

- **Hiện đã gần:** trả lời được dạng *“filter này có thể đang sai về mặt cơ hội”* (scorecard + replay + EV Phase 1).
- **Chưa đủ MR v2:** trả lời trọn vẹn *“filter này **đáng sửa** tới mức **ảnh hưởng lợi nhuận thực** và **có thể rollout an toàn** hay chưa”* — cần capital impact, move SL outcome đầy đủ, rồi threshold + governance v2.

