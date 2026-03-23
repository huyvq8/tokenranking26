"""
Báo cáo funnel signal→open từ decision_log (read-only) + gợi ý vận hành.
"""
from __future__ import annotations

import time
from collections import Counter
from pathlib import Path
from typing import Any

from core.observability.token_opportunity_scanner_health import (
    _parse_decision_ts,
    filter_rows_since,
    load_decision_log_rows_recent,
)

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_LOG = _ROOT / "data" / "decision_log.jsonl"


def _reject_blocking_stage(r: dict[str, Any]) -> str:
    pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
    st = str(pl.get("v10_blocking_stage") or pl.get("blocking_stage") or "").strip()
    if st:
        return st
    rc = str(r.get("reason_code") or "").strip()
    try:
        from core.system_v10.gate_taxonomy import v10_attribution_for_reason_code

        return str(v10_attribution_for_reason_code(rc).get("v10_blocking_stage") or "UNCLASSIFIED")
    except Exception:
        return "UNCLASSIFIED"


def _execution_policy_enabled() -> bool | None:
    try:
        from core.execution.execution_policy import load_execution_policy

        return bool(load_execution_policy().get("enabled"))
    except Exception:
        return None


def _eff_score_bucket_label(es: Any) -> str:
    if es is None:
        return "missing"
    try:
        v = float(es)
    except (TypeError, ValueError):
        return "missing"
    if v < 0.6:
        return "lt_0.6"
    if v < 0.7:
        return "0.6_0.7"
    if v < 0.8:
        return "0.7_0.8"
    if v < 0.9:
        return "0.8_0.9"
    return "gte_0.9"


def _tier_resolver_hist_bucket_from_payload(pl: dict[str, Any]) -> str:
    sb = pl.get("score_bucket")
    if isinstance(sb, str) and sb.strip():
        return sb.strip()
    es = pl.get("effective_signal_score")
    if es is None:
        return "missing"
    try:
        v = float(es)
    except (TypeError, ValueError):
        return "missing"
    if v < 0.50:
        return "lt_0.50"
    if v < 0.60:
        return "0.50_0.60"
    if v < 0.70:
        return "0.60_0.70"
    if v < 0.80:
        return "0.70_0.80"
    if v < 0.90:
        return "0.80_0.90"
    return "gte_0.90"


def _norm_sym_exec(s: Any) -> str:
    return (str(s or "").strip().upper())


_CD_DENIAL_CANON = frozenset(
    {
        "planned_r_multiple_required_for_bypass",
        "planned_r_too_low",
        "tier_not_allowed",
        "score_too_low",
        "rate_limit_exceeded",
        "policy_disabled",
    }
)


def _normalize_cd_denial(reason: str) -> str:
    r = (reason or "").strip() or "unknown"
    if r in _CD_DENIAL_CANON:
        return r
    if r in ("cooldown_bypass_disabled", "signal_none"):
        return "policy_disabled"
    if r in ("none", "unknown", ""):
        return "other"
    return "other"


def _normalize_soft_eval_denial(reason: str) -> str:
    r = (reason or "").strip() or "unknown"
    if r == "soft_gate_disabled":
        return "condition_not_soft_eligible"
    if r in ("policy_disabled", "signal_none"):
        return "policy_disabled"
    if r == "tier_not_allowed":
        return "tier_not_allowed"
    if r == "score_too_low":
        return "score_too_low"
    if r in ("none", "unknown", ""):
        return "other"
    return "other"


def _normalize_soft_path_skip(skip_reason: str) -> str:
    s = (skip_reason or "").strip()
    if s == "confirmation_disabled":
        return "condition_not_soft_eligible"
    if s in (
        "short_side_skipped",
        "apply_to_excluded",
        "cooldown_blocked_before_confirmation",
        "adaptive_reentry_strict_fail_before_confirmation",
    ):
        return "not_reached_due_to_early_reject"
    return "other"


def build_execution_funnel_report(
    *,
    decision_log_path: Path | None = None,
    window_hours: float = 24.0,
    now_ts: float | None = None,
) -> dict[str, Any]:
    p = decision_log_path or _DEFAULT_LOG
    t0 = float(now_ts if now_ts is not None else time.time())
    cutoff = t0 - float(window_hours) * 3600.0
    rows = filter_rows_since(load_decision_log_rows_recent(p), cutoff)
    rows_sorted = sorted(rows, key=lambda x: float(_parse_decision_ts(x) or 0.0))

    sum_candidates = 0
    sum_signals = 0
    sum_opened = 0
    cycles_sig_pos_open_zero = 0
    cycles_n = 0
    reason_ct: Counter[str] = Counter()
    reject_stage_ct: Counter[str] = Counter()
    gate_soft_stage_ct: Counter[str] = Counter()
    gate_soft_reason_ct: Counter[str] = Counter()
    exec_policy_soft = 0
    exec_policy_rescue = 0
    exec_policy_cooldown_bypass = 0
    tier_resolved_ct: Counter[str] = Counter()
    tier_resolved_by_strategy: Counter[tuple[str, str]] = Counter()
    eff_score_bucket_ct: Counter[str] = Counter()
    pr_none_at_tier_ct = 0
    pr_none_by_strategy: Counter[str] = Counter()
    pr_none_by_side: Counter[str] = Counter()
    soft_eval_attempted = 0
    soft_eval_applied = 0
    soft_denied_ct: Counter[str] = Counter()
    soft_path_skip_raw_ct: Counter[str] = Counter()
    soft_path_skip_norm_ct: Counter[str] = Counter()
    cd_eval_attempted = 0
    cd_eval_applied = 0
    cd_denied_ct: Counter[str] = Counter()
    cd_denial_canon_ct: Counter[str] = Counter()
    cd_denied_by_reason_by_strategy: Counter[tuple[str, str]] = Counter()
    entry_cd_denial_ct: Counter[str] = Counter()
    entry_cooldown_by_tier: Counter[str] = Counter()
    prebrain_tier_ct: Counter[str] = Counter()
    tier_score_cross: Counter[tuple[str, str]] = Counter()
    soft_tier_applied_ct: Counter[str] = Counter()
    soft_tier_denied_ct: Counter[str] = Counter()
    cd_tier_applied_ct: Counter[str] = Counter()
    cd_tier_denied_ct: Counter[str] = Counter()
    cd_eval_denied_with_pr_none_n = 0
    cooldown_hit_n = 0
    cooldown_hit_with_planned_r_none_n = 0
    cd_hit_score_cross: Counter[str] = Counter()
    soft_eval_score_cross: Counter[tuple[str, str]] = Counter()
    entry_timing_ok_n = 0
    entry_timing_fail_ct: Counter[str] = Counter()
    risk_reject_n = 0
    entry_cd_symbol_ct: Counter[str] = Counter()
    prebrain_symbol_ct: Counter[str] = Counter()
    entry_opened_n = 0
    strict_open_n = 0
    soft_open_n = 0
    open_cooldown_bypass_n = 0
    open_tradability_rescue_n = 0

    last_ab: tuple[str | None, str | None] = (None, None)
    advisory_decision_n = 0
    advisory_ok_n = 0
    ranked_top_signals_fired_match_n = 0
    ranked_top_opened_match_n = 0
    ranked_top_tier_resolved_ct: Counter[str] = Counter()
    ranked_top_entry_rejected_n = 0
    ranked_top_reject_reason_ct: Counter[str] = Counter()
    ranked_top_reject_stage_ct: Counter[str] = Counter()
    ranked_top_opened_n = 0

    tier_resolver_eval_n = 0
    tr_resolved_tier_ct: Counter[str] = Counter()
    tr_denied_ct: Counter[str] = Counter()
    tr_top_denied_ct: Counter[str] = Counter()
    tr_strong_denied_ct: Counter[str] = Counter()
    tr_score_hist_ct: Counter[str] = Counter()
    tr_strategy_tier_ct: Counter[tuple[str, str]] = Counter()
    tr_adv_tier_ct: Counter[tuple[str, str]] = Counter()
    tr_conf_tier_ct: Counter[tuple[str, str]] = Counter()
    tr_src_tier_ct: Counter[tuple[str, str]] = Counter()
    tr_has_quality_n = 0
    tr_missing_quality_n = 0
    tr_funnel_advisory_seen_n = 0
    tr_funnel_sym_strat_match_n = 0
    tr_funnel_adv_score_pass_n = 0
    tr_funnel_top_assigned_n = 0
    tr_funnel_strong_eval_n = 0
    tr_funnel_strong_assigned_n = 0
    tr_funnel_strong_score_pass_n = 0
    tr_funnel_strong_conf_pass_n = 0

    def _row_matches_advisory_best(row: dict[str, Any], ab: tuple[str | None, str | None]) -> bool:
        if not ab[0]:
            return False
        return _norm_sym_exec(row.get("symbol")) == ab[0] and str(row.get("strategy_name") or "").strip() == ab[1]

    for r in rows_sorted:
        ev = str(r.get("event") or "").strip()
        if ev == "cycle_execution_summary":
            cycles_n += 1
            pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            cands = int(pl.get("candidate_rows_after_strategy_filter") or 0)
            sigc = int(pl.get("signals_fired_count") or 0)
            opn = int(pl.get("opened_count") or 0)
            sum_candidates += cands
            sum_signals += sigc
            sum_opened += opn
            if sigc > 0 and opn == 0:
                cycles_sig_pos_open_zero += 1
        elif ev == "advisory_decision":
            advisory_decision_n += 1
            pl_ad = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            if str(pl_ad.get("status") or "") == "OK":
                advisory_ok_n += 1
            ab = pl_ad.get("advisory_best_candidate")
            if isinstance(ab, dict) and ab.get("symbol"):
                last_ab = (_norm_sym_exec(ab.get("symbol")), str(ab.get("strategy") or "").strip())
            else:
                last_ab = (None, None)
            reality = pl_ad.get("execution_reality_vs_advisory") or {}
            if reality.get("advisory_signals_fired_match"):
                ranked_top_signals_fired_match_n += 1
            if reality.get("advisory_opened_match"):
                ranked_top_opened_match_n += 1
        elif ev == "entry_rejected":
            rc = str(r.get("reason_code") or "").strip() or "UNKNOWN"
            reason_ct[rc] += 1
            _stg_er = _reject_blocking_stage(r)
            reject_stage_ct[_stg_er] += 1
            pl_er = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            if rc == "ENTRY_COOLDOWN":
                _cdr = pl_er.get("cooldown_bypass_denial_reason")
                if _cdr:
                    entry_cd_denial_ct[str(_cdr)] += 1
                _tier_cd = str(pl_er.get("execution_priority_tier") or "missing")
                entry_cooldown_by_tier[_tier_cd] += 1
                _sym_cd = _norm_sym_exec(r.get("symbol"))
                if _sym_cd:
                    entry_cd_symbol_ct[_sym_cd] += 1
            if rc == "PRE_BRAIN_TRADABILITY_GUARD":
                prebrain_tier_ct[str(pl_er.get("execution_priority_tier") or "missing")] += 1
                _sym_pb = _norm_sym_exec(r.get("symbol"))
                if _sym_pb:
                    prebrain_symbol_ct[_sym_pb] += 1
            if "RISK" in rc.upper() or "RISK" in _stg_er.upper():
                risk_reject_n += 1
            if _row_matches_advisory_best(r, last_ab):
                ranked_top_entry_rejected_n += 1
                ranked_top_reject_reason_ct[rc] += 1
                ranked_top_reject_stage_ct[_stg_er] += 1
        elif ev == "entry_gate_soft_fail":
            pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            stg = str(pl.get("stage") or "unknown")
            gate_soft_stage_ct[stg] += 1
            rcg = str(r.get("reason_code") or pl.get("reason_code") or "UNKNOWN")
            gate_soft_reason_ct[rcg] += 1
        elif ev == "execution_policy_trace":
            pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            rc = str(r.get("reason_code") or "").strip()
            if rc == "EXECUTION_POLICY_SOFT_PASS":
                exec_policy_soft += 1
            elif rc == "PRE_BRAIN_TRADABILITY_RESCUE":
                exec_policy_rescue += 1
            elif rc == "EXECUTION_POLICY_COOLDOWN_BYPASS":
                exec_policy_cooldown_bypass += 1
        elif ev == "execution_policy_activation":
            pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            ph = str(pl.get("phase") or "")
            if ph == "tier_resolver_eval":
                tier_resolver_eval_n += 1
                _rt = str(pl.get("resolved_tier") or "unknown")
                tr_resolved_tier_ct[_rt] += 1
                _st_tr = str(r.get("strategy_name") or "").strip() or "unknown"
                tr_strategy_tier_ct[(_st_tr, _rt)] += 1
                _dr = pl.get("tier_resolver_denied_reason")
                if _dr:
                    tr_denied_ct[str(_dr)] += 1
                _tdr = pl.get("top_priority_denied_reason")
                if _tdr:
                    tr_top_denied_ct[str(_tdr)] += 1
                for _sx in pl.get("strong_denied_reasons") or []:
                    if isinstance(_sx, str) and _sx.strip():
                        tr_strong_denied_ct[_sx.strip()] += 1
                tr_score_hist_ct[_tier_resolver_hist_bucket_from_payload(pl)] += 1
                _ak = str(pl.get("advisory_match_kind") or "unknown").strip()
                tr_adv_tier_ct[(_ak, _rt)] += 1
                _cbk = str(pl.get("confidence_bucket") or "missing").strip()
                tr_conf_tier_ct[(_cbk, _rt)] += 1
                _ss_pl = pl.get("signal_source")
                if _ss_pl:
                    tr_src_tier_ct[(str(_ss_pl).strip(), _rt)] += 1
                if pl.get("has_quality_score"):
                    tr_has_quality_n += 1
                else:
                    tr_missing_quality_n += 1
                tr_funnel_advisory_seen_n += int(pl.get("funnel_advisory_candidates_seen_n") or 0)
                tr_funnel_sym_strat_match_n += int(pl.get("funnel_advisory_best_matched_signal_n") or 0)
                tr_funnel_adv_score_pass_n += int(pl.get("funnel_advisory_best_score_pass_n") or 0)
                tr_funnel_top_assigned_n += int(pl.get("funnel_top_priority_assigned_n") or 0)
                if pl.get("funnel_strong_eval_seen"):
                    tr_funnel_strong_eval_n += 1
                tr_funnel_strong_assigned_n += int(pl.get("funnel_strong_assigned_n") or 0)
                tr_funnel_strong_score_pass_n += int(pl.get("funnel_strong_score_pass_n") or 0)
                tr_funnel_strong_conf_pass_n += int(pl.get("funnel_strong_confidence_pass_n") or 0)
            elif ph == "tier_resolved":
                _ttr = str(pl.get("tier") or "unknown")
                tier_resolved_ct[_ttr] += 1
                _st_r = str(r.get("strategy_name") or "").strip() or "unknown"
                tier_resolved_by_strategy[(_st_r, _ttr)] += 1
                if pl.get("planned_r_multiple_is_none"):
                    pr_none_at_tier_ct += 1
                    pr_none_by_strategy[_st_r] += 1
                    pr_none_by_side[str(pl.get("side") or "missing")] += 1
                es = pl.get("effective_signal_score")
                _bn = _eff_score_bucket_label(es)
                eff_score_bucket_ct[_bn] += 1
                tier_score_cross[(_ttr, _bn)] += 1
                if _row_matches_advisory_best(r, last_ab):
                    ranked_top_tier_resolved_ct[_ttr] += 1
            elif ph == "soft_pass_eval":
                soft_eval_attempted += 1
                _tst = str(pl.get("tier") or "unknown")
                _sb = _eff_score_bucket_label(pl.get("effective_signal_score"))
                soft_eval_score_cross[(_sb, "attempted")] += 1
                if pl.get("applied"):
                    soft_eval_applied += 1
                    soft_tier_applied_ct[_tst] += 1
                    soft_eval_score_cross[(_sb, "applied")] += 1
                else:
                    _sdr = str(pl.get("denial_reason") or "unknown")
                    soft_denied_ct[_sdr] += 1
                    soft_tier_denied_ct[_tst] += 1
            elif ph == "soft_pass_path":
                _sr = str(pl.get("skip_reason") or "unknown")
                soft_path_skip_raw_ct[_sr] += 1
                soft_path_skip_norm_ct[_normalize_soft_path_skip(_sr)] += 1
            elif ph == "cooldown_hit":
                cooldown_hit_n += 1
                if pl.get("planned_r_multiple_is_none"):
                    cooldown_hit_with_planned_r_none_n += 1
                _bkh = pl.get("effective_signal_score_bucket") or _eff_score_bucket_label(
                    pl.get("effective_signal_score")
                )
                cd_hit_score_cross[str(_bkh)] += 1
            elif ph == "entry_timing_outcome":
                if pl.get("ok"):
                    entry_timing_ok_n += 1
                else:
                    entry_timing_fail_ct[str(pl.get("reason_code") or "unknown")] += 1
            elif ph == "cooldown_bypass_eval":
                cd_eval_attempted += 1
                _tcd = str(pl.get("tier") or "unknown")
                _strat_cd = str(r.get("strategy_name") or "").strip() or "unknown"
                if pl.get("applied"):
                    cd_eval_applied += 1
                    cd_tier_applied_ct[_tcd] += 1
                else:
                    _cdr = str(pl.get("denial_reason") or "unknown")
                    cd_denied_ct[_cdr] += 1
                    cd_tier_denied_ct[_tcd] += 1
                    _cdn = _normalize_cd_denial(_cdr)
                    cd_denial_canon_ct[_cdn] += 1
                    cd_denied_by_reason_by_strategy[(_strat_cd, _cdn)] += 1
                    if pl.get("planned_r_multiple_is_none"):
                        cd_eval_denied_with_pr_none_n += 1
        elif ev == "entry_opened":
            entry_opened_n += 1
            if _row_matches_advisory_best(r, last_ab):
                ranked_top_opened_n += 1
            pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            kpi = pl.get("execution_kpi") if isinstance(pl.get("execution_kpi"), dict) else {}
            if not kpi:
                strict_open_n += 1
            else:
                if str(kpi.get("entry_timing_pass_tier") or "") == "soft":
                    soft_open_n += 1
                else:
                    strict_open_n += 1
                if kpi.get("cooldown_policy_bypass"):
                    open_cooldown_bypass_n += 1
                if kpi.get("tradability_rescue_applied"):
                    open_tradability_rescue_n += 1

    top_blocks = [{"reason_code": k, "count": v} for k, v in reason_ct.most_common(12)]
    top_by_stage = [{"blocking_stage": k, "count": v} for k, v in reject_stage_ct.most_common(12)]
    top_gate_soft_by_stage = [{"stage": k, "count": v} for k, v in gate_soft_stage_ct.most_common(8)]
    top_gate_soft_reasons = [{"reason_code": k, "count": v} for k, v in gate_soft_reason_ct.most_common(12)]
    conv = (sum_opened / sum_signals * 100.0) if sum_signals > 0 else None
    signal_to_open_from_events = (entry_opened_n / sum_signals * 100.0) if sum_signals > 0 else None

    pol_en = _execution_policy_enabled()
    exec_trace_n = exec_policy_soft + exec_policy_rescue + exec_policy_cooldown_bypass
    telemetry_issues: list[str] = []
    if pol_en is False and exec_trace_n > 0:
        telemetry_issues.append(
            "execution_policy.enabled=false nhưng có execution_policy_trace — kiểm tra spam hoặc code path."
        )
    if pol_en is False and (soft_open_n > 0 or open_cooldown_bypass_n > 0 or open_tradability_rescue_n > 0):
        telemetry_issues.append(
            "execution_policy tắt nhưng entry_opened có execution_kpi soft/bypass/rescue — dữ liệu không nhất quán."
        )

    alerts: list[str] = []
    alerts.extend(telemetry_issues)
    if conv is not None and conv < 3.0:
        alerts.append(f"Signal→open ~{conv:.1f}% trong {window_hours:.0f}h — thấp (kiểm tra entry filter / risk / sizing).")
    if cycles_sig_pos_open_zero >= 5:
        alerts.append(f"{cycles_sig_pos_open_zero} cycle có signals>0 nhưng opened=0 — tắc execution.")
    if reason_ct.get("ENTRY_WEAK_BODY", 0) > reason_ct.get("PRE_BRAIN_TRADABILITY_GUARD", 0) * 3:
        alerts.append("ENTRY_WEAK_BODY rất cao vs guard — cân nhắc nới confirmation hoặc bật execution_policy (soft-pass).")

    if pol_en is True and tier_resolver_eval_n >= 30 and int(tr_resolved_tier_ct.get("strong", 0)) == 0:
        alerts.append(
            "Tier resolver: 0× strong trong cửa sổ — xem `tier_resolver_eval` + strong_denied_reasons vs `tier_thresholds.strong`."
        )
    if tier_resolver_eval_n >= 30:
        _pct_n = 100.0 * float(tr_resolved_tier_ct.get("normal", 0)) / float(tier_resolver_eval_n)
        if _pct_n >= 95.0:
            alerts.append(
                f"Tier resolver all-normal ~{_pct_n:.1f}% — kiểm tra advisory match, strong thresholds, strategy overrides."
            )
    if tr_funnel_advisory_seen_n >= 20 and int(tr_resolved_tier_ct.get("top_priority", 0)) == 0:
        alerts.append(
            "Advisory rows seen (tier_resolver) nhưng 0× top_priority — mismatch symbol/strategy, stale advisory, hoặc min_advisory_score cao."
        )
    _mid_score_n = sum(int(tr_score_hist_ct.get(b, 0)) for b in ("0.60_0.70", "0.70_0.80", "lt_0.50", "0.50_0.60"))
    if (
        tier_resolver_eval_n >= 30
        and int(tr_strong_denied_ct.get("score_below_strong_threshold", 0))
        > int(tr_strong_denied_ct.get("confidence_below_strong_threshold", 0)) * 2
        and _mid_score_n > int(tier_resolver_eval_n * 0.5)
    ):
        alerts.append(
            "Strong min effective score có thể cao hơn phân phối thực tế — đối chiếu score_distribution vs `tier_thresholds.strong`."
        )

    suggestions: list[str] = [
        "Xem `config/execution_policy.v1.json` (`enabled: true`) để bật soft-pass / rescue có kiểm soát.",
        "Điều chỉnh `config/entry_timing.v1.json` (body_ratio, volume_spike) nếu chưa bật execution_policy.",
        "Giảm cooldown / adaptive reentry trong `config/adaptive_reentry.v1.json` nếu ENTRY_COOLDOWN áp đảo.",
        "Nới `sizing.pre_brain_tradability_guard` hoặc volatility_guard trong `profit.active.json` (có rủi ro size nhỏ).",
    ]

    try:
        from core.observability.execution_policy_diagnostics import execution_policy_config_snapshot

        _ep_snap = execution_policy_config_snapshot()
    except Exception:
        _ep_snap = {"error": "execution_policy_config_snapshot_failed"}

    _tier_hist_order = (
        "lt_0.50",
        "0.50_0.60",
        "0.60_0.70",
        "0.70_0.80",
        "0.80_0.90",
        "gte_0.90",
        "missing",
    )
    tier_resolver_diagnostics: dict[str, Any] = {
        "tier_resolver_input_coverage": {
            "events_n": int(tier_resolver_eval_n),
            "has_quality_score_n": int(tr_has_quality_n),
            "missing_quality_score_n": int(tr_missing_quality_n),
        },
        "by_resolved_tier": [{"tier": k, "count": v} for k, v in tr_resolved_tier_ct.most_common()],
        "tier_resolver_denied_by_reason": [{"reason": k, "count": v} for k, v in tr_denied_ct.most_common(40)],
        "strong_denied_by_reason": [{"reason": k, "count": v} for k, v in tr_strong_denied_ct.most_common(40)],
        "top_priority_denied_by_reason": [{"reason": k, "count": v} for k, v in tr_top_denied_ct.most_common(40)],
        "score_distribution": [
            {"bucket": b, "count": int(tr_score_hist_ct.get(b, 0))} for b in _tier_hist_order
        ],
        "cross_tab_strategy_x_resolved_tier": [
            {"strategy": a, "resolved_tier": b, "count": n}
            for (a, b), n in tr_strategy_tier_ct.most_common(120)
        ],
        "cross_tab_advisory_match_x_resolved_tier": [
            {"advisory_match_kind": a, "resolved_tier": b, "count": n}
            for (a, b), n in tr_adv_tier_ct.most_common(80)
        ],
        "cross_tab_confidence_bucket_x_resolved_tier": [
            {"confidence_bucket": a, "resolved_tier": b, "count": n}
            for (a, b), n in tr_conf_tier_ct.most_common(80)
        ],
        "cross_tab_signal_source_x_resolved_tier": [
            {"signal_source": a, "resolved_tier": b, "count": n}
            for (a, b), n in tr_src_tier_ct.most_common(80)
        ],
        "top_priority_eligibility_funnel": {
            "advisory_candidates_seen_n": int(tr_funnel_advisory_seen_n),
            "advisory_best_matched_signal_n": int(tr_funnel_sym_strat_match_n),
            "advisory_best_score_pass_n": int(tr_funnel_adv_score_pass_n),
            "top_priority_assigned_n": int(tr_funnel_top_assigned_n),
        },
        "strong_eligibility_funnel": {
            "strong_eval_seen_n": int(tr_funnel_strong_eval_n),
            "strong_score_pass_n": int(tr_funnel_strong_score_pass_n),
            "strong_confidence_pass_n": int(tr_funnel_strong_conf_pass_n),
            "strong_assigned_n": int(tr_funnel_strong_assigned_n),
        },
        "note_apply_opportunity_ranking": (
            "Không đổi execution.apply_opportunity_ranking trong pass này; nếu bật, phạm vi symbol execution có thể thu hẹp theo execution_scope_top."
        ),
    }

    _tier_total = sum(tier_resolved_ct.values()) or 0
    _cd_pr_none_pct = (
        round(100.0 * float(cd_eval_denied_with_pr_none_n) / float(cd_eval_attempted), 2)
        if cd_eval_attempted
        else None
    )
    _cd_hit_pr_none_pct = (
        round(100.0 * float(cooldown_hit_with_planned_r_none_n) / float(cooldown_hit_n), 2)
        if cooldown_hit_n
        else None
    )

    soft_deny_merged_ct: Counter[str] = Counter()
    for _k, _v in soft_denied_ct.items():
        soft_deny_merged_ct[_normalize_soft_eval_denial(str(_k))] += _v
    for _k, _v in soft_path_skip_norm_ct.items():
        soft_deny_merged_ct[str(_k)] += _v

    _cd_reason_order = [
        "planned_r_multiple_required_for_bypass",
        "planned_r_too_low",
        "tier_not_allowed",
        "score_too_low",
        "rate_limit_exceeded",
        "policy_disabled",
        "other",
    ]
    _soft_reason_order = [
        "tier_not_allowed",
        "score_too_low",
        "condition_not_soft_eligible",
        "policy_disabled",
        "not_reached_due_to_early_reject",
        "other",
    ]

    table_tier_distribution: list[dict[str, Any]] = []
    for _t in ("normal", "strong", "top_priority"):
        _c = int(tier_resolved_ct.get(_t, 0))
        table_tier_distribution.append(
            {
                "slice": "total",
                "tier": _t,
                "strategy": None,
                "count": _c,
                "pct_of_tier_events": round(100.0 * _c / _tier_total, 2) if _tier_total else None,
            }
        )
    _oth = int(_tier_total - sum(int(tier_resolved_ct.get(x, 0)) for x in ("normal", "strong", "top_priority")))
    if _oth > 0:
        table_tier_distribution.append(
            {
                "slice": "total",
                "tier": "other_tier_labels",
                "strategy": None,
                "count": _oth,
                "pct_of_tier_events": round(100.0 * _oth / _tier_total, 2) if _tier_total else None,
            }
        )
    for (_st, _ti), _c in sorted(tier_resolved_by_strategy.items(), key=lambda x: (-x[1], x[0][0], x[0][1]))[:80]:
        table_tier_distribution.append(
            {"slice": "by_strategy", "tier": _ti, "strategy": _st, "count": int(_c), "pct_of_tier_events": None}
        )

    table_cd_denied: list[dict[str, Any]] = []
    for _r in _cd_reason_order:
        table_cd_denied.append({"denial_reason": _r, "count": int(cd_denial_canon_ct.get(_r, 0))})

    table_planned_r_none: list[dict[str, Any]] = [
        {
            "metric": "tier_resolved_with_planned_r_none_n",
            "value": int(pr_none_at_tier_ct),
            "note": "From phase=tier_resolved",
        },
        {
            "metric": "cooldown_bypass_eval_denied_with_planned_r_none_n",
            "value": int(cd_eval_denied_with_pr_none_n),
            "note": "Bypass evaluated false & planned_r None",
        },
        {
            "metric": "cooldown_hit_with_planned_r_none_n",
            "value": int(cooldown_hit_with_planned_r_none_n),
            "note": "Cooldown wall hit (phase=cooldown_hit)",
        },
        {
            "metric": "pct_cd_bypass_eval_denied_due_to_planned_r_none",
            "value": _cd_pr_none_pct,
            "note": "% of cooldown_bypass_eval attempts",
        },
        {
            "metric": "pct_cooldown_hit_with_planned_r_none",
            "value": _cd_hit_pr_none_pct,
            "note": "% of cooldown_hit events",
        },
    ]
    for _st, _n in pr_none_by_strategy.most_common(40):
        table_planned_r_none.append(
            {"metric": "planned_r_none_by_strategy", "strategy": _st, "count": int(_n), "note": "tier_resolved"}
        )
    for _sd, _n in pr_none_by_side.most_common(10):
        table_planned_r_none.append(
            {"metric": "planned_r_none_by_side", "side": _sd, "count": int(_n), "note": "tier_resolved"}
        )

    table_soft_denied: list[dict[str, Any]] = []
    for _r in _soft_reason_order:
        table_soft_denied.append({"denial_reason": _r, "count": int(soft_deny_merged_ct.get(_r, 0))})

    table_pre_brain_by_tier: list[dict[str, Any]] = [
        {"execution_priority_tier": k, "count": v} for k, v in prebrain_tier_ct.most_common(20)
    ]

    table_ranked_top: list[dict[str, Any]] = [
        {"metric": "advisory_decision_events_n", "count": int(advisory_decision_n)},
        {"metric": "advisory_status_ok_n", "count": int(advisory_ok_n)},
        {
            "metric": "ranked_top_signals_fired_match_n",
            "count": int(ranked_top_signals_fired_match_n),
            "note": "Sum of advisory_signals_fired_match per advisory_decision row",
        },
        {
            "metric": "ranked_top_opened_match_n",
            "count": int(ranked_top_opened_match_n),
            "note": "Sum of advisory_opened_match per advisory_decision row",
        },
        {"metric": "ranked_top_entry_rejected_n", "count": int(ranked_top_entry_rejected_n)},
        {"metric": "ranked_top_opened_n", "count": int(ranked_top_opened_n)},
    ]
    for _t, _c in ranked_top_tier_resolved_ct.most_common():
        table_ranked_top.append({"metric": "tier_distribution_at_tier_resolved", "tier": _t, "count": int(_c)})
    for _rc, _c in ranked_top_reject_reason_ct.most_common(15):
        table_ranked_top.append({"metric": "entry_reject_reason_code", "reason_code": _rc, "count": int(_c)})
    for _sg, _c in ranked_top_reject_stage_ct.most_common(15):
        table_ranked_top.append({"metric": "entry_reject_blocking_stage", "blocking_stage": _sg, "count": int(_c)})

    execution_policy_diagnostic_tables: dict[str, Any] = {
        "tier_distribution": table_tier_distribution,
        "cooldown_bypass_denied_by_reason": table_cd_denied,
        "planned_r_multiple_none_breakdown": table_planned_r_none,
        "soft_pass_denied_by_reason": table_soft_denied,
        "pre_brain_tradability_guard_by_tier": table_pre_brain_by_tier,
        "ranked_top_rejects_and_tiers": table_ranked_top,
        "notes": {
            "ranked_top_correlation": (
                "Events after each advisory_decision row (time-sorted) match last advisory_best (symbol, strategy); "
                "advisory usually logs end-of-cycle — prior-cycle last_ab may label the next cycle’s tier_resolved."
            ),
        },
    }

    cross_tab_cooldown_hit_x_score = [
        {"score_bucket": k, "count": v} for k, v in sorted(cd_hit_score_cross.items(), key=lambda x: -x[1])
    ]
    cross_tab_soft_eval_x_score: list[dict[str, Any]] = []
    for (_b, _kind), _n in sorted(soft_eval_score_cross.items(), key=lambda x: (-x[1], x[0][0], x[0][1])):
        cross_tab_soft_eval_x_score.append({"score_bucket": _b, "kind": _kind, "count": int(_n)})

    cd_denied_by_strat_rows: list[dict[str, Any]] = []
    for (_s, _r), _n in sorted(cd_denied_by_reason_by_strategy.items(), key=lambda x: (-x[1], x[0][0], x[0][1]))[
        :80
    ]:
        cd_denied_by_strat_rows.append({"strategy": _s, "denial_reason": _r, "count": int(_n)})

    ordering_visibility = {
        "signals_fired_n": int(sum_signals),
        "cooldown_hit_n": int(cooldown_hit_n),
        "soft_pass_gate_reached_n": int(soft_eval_attempted),
        "soft_pass_path_skip_total_n": int(sum(soft_path_skip_raw_ct.values())),
        "entry_timing_pass_n": int(entry_timing_ok_n),
        "entry_timing_fail_by_reason": [{"reason_code": k, "count": v} for k, v in entry_timing_fail_ct.most_common(20)],
        "pre_brain_tradability_guard_reject_n": int(sum(prebrain_tier_ct.values())),
        "pre_brain_reject_after_timing_pass_n": int(sum(prebrain_tier_ct.values())),
        "risk_rejected_n": int(risk_reject_n),
        "opened_n_cycle_rollup": int(sum_opened),
        "opened_n_entry_opened_events": int(entry_opened_n),
        "entry_cooldown_by_tier": [{"tier": k, "count": v} for k, v in entry_cooldown_by_tier.most_common(20)],
        "pre_brain_tradability_guard_by_tier": [
            {"execution_priority_tier": k, "count": v} for k, v in prebrain_tier_ct.most_common(20)
        ],
    }

    activation_rollups = {
        "tier_resolved_counts": [{"tier": k, "count": v} for k, v in tier_resolved_ct.most_common()],
        "tier_resolved_counts_scalar": {
            "normal": int(tier_resolved_ct.get("normal", 0)),
            "strong": int(tier_resolved_ct.get("strong", 0)),
            "top_priority": int(tier_resolved_ct.get("top_priority", 0)),
        },
        "tier_resolved_by_strategy": [
            {"strategy": a, "tier": b, "count": n} for (a, b), n in tier_resolved_by_strategy.most_common(80)
        ],
        "effective_signal_score_buckets": [{"bucket": k, "count": v} for k, v in eff_score_bucket_ct.most_common()],
        "tier_resolved_with_planned_r_none_n": pr_none_at_tier_ct,
        "planned_r_none_by_strategy": [{"strategy": k, "count": v} for k, v in pr_none_by_strategy.most_common(40)],
        "planned_r_none_by_side": [{"side": k, "count": v} for k, v in pr_none_by_side.most_common(10)],
        "pct_cd_bypass_eval_denied_due_to_planned_r_none": _cd_pr_none_pct,
        "pct_cooldown_hit_with_planned_r_none": _cd_hit_pr_none_pct,
        "cooldown_funnel": {
            "cooldown_hit_n": int(cooldown_hit_n),
            "cooldown_bypass_attempted_n": int(cd_eval_attempted),
            "cooldown_bypass_applied_n": int(cd_eval_applied),
            "cooldown_bypass_opened_n": int(open_cooldown_bypass_n),
            "cooldown_hit_with_planned_r_none_n": int(cooldown_hit_with_planned_r_none_n),
        },
        "soft_pass_funnel": {
            "soft_eligible_gate_reached_n": int(soft_eval_attempted),
            "soft_pass_attempted_n": int(soft_eval_attempted),
            "soft_pass_applied_n": int(soft_eval_applied),
            "soft_pass_opened_n": int(soft_open_n),
            "soft_pass_path_skip_by_reason": [
                {"skip_reason": k, "count": v} for k, v in soft_path_skip_raw_ct.most_common(30)
            ],
        },
        "attempted_applied_opened": {
            "soft_pass": {
                "reached_confirmation_soft_gate_n": int(soft_eval_attempted),
                "applied_n": int(soft_eval_applied),
                "opened_n": int(soft_open_n),
            },
            "cooldown_bypass": {
                "cooldown_wall_hit_n": int(cooldown_hit_n),
                "bypass_evaluated_n": int(cd_eval_attempted),
                "bypass_applied_n": int(cd_eval_applied),
                "opened_with_bypass_n": int(open_cooldown_bypass_n),
            },
        },
        "cooldown_denied_by_reason_canonical": [{"reason": r, "count": int(cd_denial_canon_ct.get(r, 0))} for r in _cd_reason_order],
        "cooldown_denied_by_reason_by_strategy": cd_denied_by_strat_rows,
        "soft_pass_denied_by_reason_canonical": [{"reason": r, "count": int(soft_deny_merged_ct.get(r, 0))} for r in _soft_reason_order],
        "cross_tab_cooldown_hit_x_score_bucket": cross_tab_cooldown_hit_x_score,
        "cross_tab_soft_eval_x_score_bucket": cross_tab_soft_eval_x_score,
        "tier_x_effective_score_bucket": [
            {"tier": a, "bucket": b, "count": n} for (a, b), n in tier_score_cross.most_common(80)
        ],
        "ranked_top_advisory": {
            "advisory_decision_events_n": int(advisory_decision_n),
            "advisory_status_ok_n": int(advisory_ok_n),
            "signals_fired_match_sum_n": int(ranked_top_signals_fired_match_n),
            "opened_match_sum_n": int(ranked_top_opened_match_n),
            "tier_resolved_while_best_counts": [
                {"tier": k, "count": v} for k, v in ranked_top_tier_resolved_ct.most_common()
            ],
            "entry_rejected_while_best_n": int(ranked_top_entry_rejected_n),
            "entry_opened_while_best_n": int(ranked_top_opened_n),
        },
        "top_symbols_entry_cooldown": [{"symbol": k, "count": v} for k, v in entry_cd_symbol_ct.most_common(15)],
        "top_symbols_pre_brain_guard": [{"symbol": k, "count": v} for k, v in prebrain_symbol_ct.most_common(15)],
        "ordering_visibility": ordering_visibility,
        "tier_resolver_diagnostics": tier_resolver_diagnostics,
        "soft_pass_eval": {
            "attempted_n": soft_eval_attempted,
            "applied_n": soft_eval_applied,
            "denied_by_reason": [{"reason": k, "count": v} for k, v in soft_denied_ct.most_common(20)],
        },
        "cooldown_bypass_eval": {
            "attempted_n": cd_eval_attempted,
            "applied_n": cd_eval_applied,
            "denied_by_reason": [{"reason": k, "count": v} for k, v in cd_denied_ct.most_common(20)],
        },
        "entry_rejected_entry_cooldown_bypass_denial": [
            {"reason": k, "count": v} for k, v in entry_cd_denial_ct.most_common(20)
        ],
        "pre_brain_tradability_guard_by_tier": [
            {"execution_priority_tier": k, "count": v} for k, v in prebrain_tier_ct.most_common(20)
        ],
        "soft_pass_by_tier": {
            "applied": [{"tier": k, "count": v} for k, v in soft_tier_applied_ct.most_common()],
            "denied": [{"tier": k, "count": v} for k, v in soft_tier_denied_ct.most_common()],
        },
        "cooldown_bypass_eval_by_tier": {
            "applied": [{"tier": k, "count": v} for k, v in cd_tier_applied_ct.most_common()],
            "denied": [{"tier": k, "count": v} for k, v in cd_tier_denied_ct.most_common()],
        },
        "cooldown_bypass_eval_denied_with_planned_r_none_n": cd_eval_denied_with_pr_none_n,
        "note": (
            "execution_policy_activation events are diagnostics-only (no trade behavior change). "
            "trace=0 with attempted>0 => soft/bypass never succeeded through entry_timing (see denied_by_reason). "
            "PRE_BRAIN rejects happen after entry_timing passes — ordering: edge pipeline before pre_brain guard."
        ),
    }

    kpi_snapshot = {
        "signal_to_open_pct_cycle_rollup": round(conv, 3) if conv is not None else None,
        "signal_to_open_pct_entry_opened_events": round(signal_to_open_from_events, 3)
        if signal_to_open_from_events is not None
        else None,
        "entry_opened_event_n": entry_opened_n,
        "strict_open_count": strict_open_n,
        "soft_open_count": soft_open_n,
        "cooldown_bypass_open_count": open_cooldown_bypass_n,
        "tradability_rescue_open_count": open_tradability_rescue_n,
        "fast_stopout_rate_after_soft_pass": {
            "status": "use_db_report",
            "note": "Đã có `execution_kpi_json` trên Trade close — dùng `build_execution_outcome_report` / `scripts/report_execution_outcomes.py` (slice soft.fast_stopout_rate_pct).",
            "soft_opens_in_window_n": soft_open_n,
        },
    }

    return {
        "window_hours": window_hours,
        "generated_at_unix": int(t0),
        "execution_policy_enabled": pol_en,
        "funnel_sums": {
            "cycle_rows_n": cycles_n,
            "sum_candidate_rows_after_strategy_filter": sum_candidates,
            "sum_signals_fired_count": sum_signals,
            "sum_opened_count": sum_opened,
            "signal_to_open_pct": round(conv, 3) if conv is not None else None,
        },
        "cycles_signals_gt_zero_opens_zero": cycles_sig_pos_open_zero,
        "top_entry_reject_reasons": top_blocks,
        "top_entry_reject_by_blocking_stage": top_by_stage,
        "entry_gate_soft_fail": {
            "by_stage": top_gate_soft_by_stage,
            "top_reason_codes": top_gate_soft_reasons,
        },
        "execution_policy_telemetry": {
            "soft_pass_entry_timing_n": exec_policy_soft,
            "pre_brain_rescue_n": exec_policy_rescue,
            "cooldown_bypass_n": exec_policy_cooldown_bypass,
            "execution_policy_trace_total_n": exec_trace_n,
        },
        "execution_policy_resolved_config": _ep_snap,
        "execution_policy_activation_rollups": activation_rollups,
        "kpi_snapshot": kpi_snapshot,
        "execution_policy_diagnostic_tables": execution_policy_diagnostic_tables,
        "telemetry_sanity": {
            "issues": telemetry_issues,
            "execution_policy_enabled": pol_en,
        },
        "system_alerts": alerts,
        "suggested_actions": suggestions,
    }


__all__ = ["build_execution_funnel_report"]
