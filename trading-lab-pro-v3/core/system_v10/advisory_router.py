"""
System v10 Phase 4a — advisory router (chỉ observability).
Chọn advisory_best_candidate từ ranked_opportunities (+ ranking_validation tùy chọn);
không ảnh hưởng mở lệnh thật.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from core.observability.decision_log import log_decision
from core.system_v10.config import is_system_v10_enabled, load_system_v10_config
from core.system_v10.ranking_validation import build_ranking_validation_report
from core.system_v10.scan_snapshot import read_system_v10_scan_snapshot

_ROOT = Path(__file__).resolve().parent.parent.parent


def is_phase4a_advisory_router_enabled() -> bool:
    if not is_system_v10_enabled():
        return False
    p4 = load_system_v10_config().get("phase4a_advisory_router") or {}
    return bool(p4.get("enabled", False))


def _norm_sym(s: Any) -> str:
    return str(s or "").strip().upper()


def _norm_strat(s: Any) -> str:
    return str(s or "").strip()


def _pair_key(row: dict[str, Any]) -> tuple[str, str] | None:
    sym = _norm_sym(row.get("symbol"))
    st = _norm_strat(row.get("strategy") or row.get("strategy_name"))
    if not sym or not st:
        return None
    return (sym, st)


def _top_reason_tags(row: dict[str, Any], *, limit: int) -> list[str]:
    tags = row.get("reason_tags")
    if not isinstance(tags, list):
        return []
    out: list[str] = []
    for t in tags:
        ts = str(t).strip()
        if ts and ts not in out:
            out.append(ts)
        if len(out) >= limit:
            break
    return out


def _slim_signal(s: dict[str, Any]) -> dict[str, Any]:
    return {
        "symbol": _norm_sym(s.get("symbol")),
        "strategy_name": _norm_strat(s.get("strategy_name")),
    }


def _slim_opened(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "symbol": _norm_sym(p.get("symbol")),
        "strategy_name": _norm_strat(p.get("strategy_name") or p.get("strategy")),
    }


def _peer_why_not_chosen(
    *,
    chosen_row: dict[str, Any],
    peer: dict[str, Any],
    chosen_score: float,
) -> list[dict[str, Any]]:
    ps = float(peer.get("final_opportunity_score") or 0)
    reasons: list[dict[str, Any]] = [
        {
            "code": "LOWER_FINAL_OPPORTUNITY_SCORE_VS_CHOSEN",
            "detail": f"final_opportunity_score {ps:.4f} < chosen {chosen_score:.4f}",
            "delta_final": round(chosen_score - ps, 6),
        }
    ]
    if _pair_key(peer) == _pair_key(chosen_row):
        reasons.append({"code": "SAME_PAIR_AS_CHOSEN", "detail": "unexpected duplicate ranked row"})
    return reasons


def _validation_labels(windows_hours: list[int]) -> list[str]:
    labels: list[str] = []
    for h in windows_hours:
        if h < 48:
            labels.append(f"{int(h)}h")
        elif int(h) == 168:
            labels.append("7d")
        else:
            labels.append(f"{int(h)}h")
    return labels


def _trim_validation_for_payload(rep: dict[str, Any], *, window_labels: list[str]) -> dict[str, Any]:
    if not rep.get("ok"):
        return {"ok": False, "error": rep.get("error")}
    win = rep.get("windows") or {}
    slim: dict[str, Any] = {}
    for lb in window_labels:
        if lb in win:
            slim[lb] = win[lb]
    return {
        "ok": True,
        "snapshot_written_at_unix": rep.get("snapshot_written_at_unix"),
        "windows": slim,
        "top_ranked_but_blocked": {
            k: v for k, v in (rep.get("top_ranked_but_blocked") or {}).items() if k in slim
        },
    }


def build_advisory_decision_payload(
    *,
    ranked_opportunities: dict[str, Any],
    cycle_reality: dict[str, Any],
    validation_report: dict[str, Any] | None = None,
    validation_window_labels: list[str] | None = None,
    why_not_chosen_peer_n: int = 8,
    reason_tags_limit: int = 12,
    schema_phase: int = 4,
) -> dict[str, Any]:
    """
    Deterministic: ưu tiên execution_scope_top[0]; nếu rỗng → all_strategy_top[0].
    """
    ex_top = [x for x in (ranked_opportunities.get("execution_scope_top") or []) if isinstance(x, dict)]
    all_top = [x for x in (ranked_opportunities.get("all_strategy_top") or []) if isinstance(x, dict)]
    missed = [x for x in (ranked_opportunities.get("missed_due_to_execution_scope") or []) if isinstance(x, dict)]

    chosen: dict[str, Any] | None = None
    chosen_source: str | None = None
    used_all_fallback = False
    if ex_top:
        chosen, chosen_source = ex_top[0], "execution_scope_top"
    elif all_top:
        chosen, chosen_source = all_top[0], "all_strategy_top"
        used_all_fallback = True

    opened = cycle_reality.get("opened_positions") or []
    if not isinstance(opened, list):
        opened = []
    signals_fired = cycle_reality.get("signals_fired") or []
    if not isinstance(signals_fired, list):
        signals_fired = []

    opened_slim = [_slim_opened(p) for p in opened if isinstance(p, dict)]
    sig_slim = [_slim_signal(s) for s in signals_fired if isinstance(s, dict)]

    advisory_best: dict[str, Any] | None = None
    chosen_k: tuple[str, str] | None = None
    chosen_score = 0.0
    if chosen is not None and chosen_source:
        chosen_k = _pair_key(chosen)
        chosen_score = float(chosen.get("final_opportunity_score") or 0)
        sym, st = chosen_k
        advisory_best = {
            "symbol": sym,
            "strategy": st,
            "final_opportunity_score": chosen.get("final_opportunity_score"),
            "strategy_score": chosen.get("strategy_score"),
            "tradability_score": chosen.get("tradability_score"),
            "execution_readiness_score": chosen.get("execution_readiness_score"),
            "top_reason_tags": _top_reason_tags(chosen, limit=reason_tags_limit),
            "chosen_from_list": chosen_source,
        }

    primary_list = ex_top if chosen_source == "execution_scope_top" else all_top
    peers_out: list[dict[str, Any]] = []
    if chosen is not None and primary_list:
        npeer = max(0, int(why_not_chosen_peer_n))
        for peer in primary_list[1 : 1 + npeer]:
            pk = _pair_key(peer)
            if not pk or (chosen_k and pk == chosen_k):
                continue
            peers_out.append(
                {
                    "symbol": pk[0],
                    "strategy": pk[1],
                    "final_opportunity_score": peer.get("final_opportunity_score"),
                    "why_not_chosen": _peer_why_not_chosen(
                        chosen_row=chosen, peer=peer, chosen_score=chosen_score
                    ),
                }
            )

    missed_stronger: list[dict[str, Any]] = []
    if chosen is not None and missed:
        for m in missed:
            if not isinstance(m, dict):
                continue
            mf = float(m.get("final_opportunity_score") or 0)
            if mf > chosen_score:
                mk = _pair_key(m)
                if not mk:
                    continue
                missed_stronger.append(
                    {
                        "symbol": mk[0],
                        "strategy": mk[1],
                        "final_opportunity_score": m.get("final_opportunity_score"),
                        "note": "Higher final_opportunity_score than advisory chosen but not in execution_symbols at snapshot time",
                    }
                )
        missed_stronger.sort(
            key=lambda x: (-float(x.get("final_opportunity_score") or 0), x.get("symbol"), x.get("strategy"))
        )
        missed_stronger = missed_stronger[:5]

    match_open = False
    match_sig = False
    if chosen_k:
        c_sym, c_st = chosen_k
        for o in opened_slim:
            if o.get("symbol") == c_sym and o.get("strategy_name") == c_st:
                match_open = True
                break
        for s in sig_slim:
            if s.get("symbol") == c_sym and s.get("strategy_name") == c_st:
                match_sig = True
                break

    scope = cycle_reality.get("strategy_scope_in_cycle")
    reality = {
        "strategy_scope_in_cycle": list(scope) if isinstance(scope, list) else scope,
        "cycle_opened_positions_n": len(opened_slim),
        "cycle_signals_fired_n": len(sig_slim),
        "opened_positions_slim": opened_slim[:30],
        "signals_fired_slim": sig_slim[:40],
        "advisory_opened_match": match_open,
        "advisory_signals_fired_match": match_sig,
        "comment": "So sánh (symbol, strategy) advisory vs cycle thực tế; không khẳng định nhân quả.",
    }

    top_missed: dict[str, Any] | None = None
    if missed and isinstance(missed[0], dict):
        mk0 = _pair_key(missed[0])
        if mk0:
            top_missed = {
                "symbol": mk0[0],
                "strategy": mk0[1],
                "final_opportunity_score": missed[0].get("final_opportunity_score"),
            }

    missed_scope_panel: dict[str, Any] = {
        "advisory_used_all_strategy_fallback": used_all_fallback,
        "top_missed_due_to_execution_scope": top_missed,
        "missed_scope_stronger_than_chosen": missed_stronger,
        "show_when": "Khi không có execution_scope_top hoặc có missed score cao hơn chosen trong snapshot.",
    }

    val_payload: dict[str, Any] | None = None
    if validation_report is not None and validation_window_labels:
        val_payload = _trim_validation_for_payload(validation_report, window_labels=validation_window_labels)

    return {
        "schema_phase": schema_phase,
        "phase": "4a_advisory_router",
        "status": "OK" if advisory_best else "NO_RANKED_CANDIDATE",
        "advisory_best_candidate": advisory_best,
        "why_not_chosen_for_top_peers": peers_out,
        "execution_reality_vs_advisory": reality,
        "missed_due_to_execution_scope_context": missed_scope_panel,
        "ranking_validation_excerpt": val_payload,
    }


def _default_persist_path() -> Path:
    rel = str(
        (load_system_v10_config().get("phase4a_advisory_router") or {}).get("persist_last_path")
        or "storage/system_v10_advisory_last.json"
    )
    p = Path(rel)
    if not p.is_absolute():
        p = _ROOT / p
    return p


def persist_advisory_decision(payload: dict[str, Any], path: Path | None = None) -> bool:
    p = path or _default_persist_path()
    try:
        if isinstance(payload, dict) and "persisted_at_unix" not in payload:
            payload = {**payload, "persisted_at_unix": int(time.time())}
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(p)
        return True
    except Exception:
        return False


def read_last_advisory_decision(path: Path | None = None) -> dict[str, Any] | None:
    p = path or _default_persist_path()
    if not p.exists():
        return None
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except Exception:
        return None


def maybe_emit_phase4a_advisory_decision(
    *,
    signals_fired: list[dict[str, Any]],
    opened_positions: list[dict[str, Any]],
    strategy_scope_names: list[str],
) -> dict[str, Any] | None:
    """
    Gọi cuối cycle sau cycle_execution_summary. Trả payload nếu emit, None nếu bỏ qua.
    """
    if not is_phase4a_advisory_router_enabled():
        return None
    snap = read_system_v10_scan_snapshot()
    if not isinstance(snap, dict):
        return None
    ro = ((snap.get("scanner") or {}).get("ranked_opportunities") if isinstance(snap.get("scanner"), dict) else None)
    if not isinstance(ro, dict):
        return None

    cfg = load_system_v10_config().get("phase4a_advisory_router") or {}
    peer_n = max(0, int(cfg.get("why_not_chosen_peer_n", 8) or 8))
    tags_n = max(3, int(cfg.get("reason_tags_limit", 12) or 12))
    win_hours = cfg.get("ranking_validation_windows_hours") or [24]
    wh: list[int] = []
    for x in win_hours:
        try:
            xi = int(x)
            if xi > 0:
                wh.append(xi)
        except Exception:
            continue
    if not wh:
        wh = [24]
    include_val = bool(cfg.get("include_ranking_validation", True))

    val_rep: dict[str, Any] | None = None
    if include_val:
        try:
            val_rep = build_ranking_validation_report(
                snapshot=snap,
                windows_hours=tuple(wh),
                top_reject_n=int(cfg.get("top_reject_codes_n", 8) or 8),
                top_blocked_n=int(cfg.get("top_blocked_list_n", 10) or 10),
                now_ts=time.time(),
            )
        except Exception:
            val_rep = None

    vlabels = _validation_labels(wh)
    cycle_reality = {
        "signals_fired": signals_fired,
        "opened_positions": opened_positions,
        "strategy_scope_in_cycle": list(strategy_scope_names or []),
    }
    payload = build_advisory_decision_payload(
        ranked_opportunities=ro,
        cycle_reality=cycle_reality,
        validation_report=val_rep,
        validation_window_labels=vlabels if val_rep is not None else [],
        why_not_chosen_peer_n=peer_n,
        reason_tags_limit=tags_n,
    )
    payload["emitted_at_unix"] = int(time.time())
    payload["snapshot_written_at_unix"] = snap.get("written_at_unix")

    sym_log = None
    st_log = None
    ab = payload.get("advisory_best_candidate")
    if isinstance(ab, dict):
        sym_log = ab.get("symbol")
        st_log = ab.get("strategy")

    try:
        log_decision(
            "advisory_decision",
            payload,
            symbol=sym_log,
            strategy_name=st_log,
            reason_code="ADVISORY_ROUTER_V1",
        )
    except Exception:
        pass
    persist_advisory_decision(payload)
    return payload


__all__ = [
    "build_advisory_decision_payload",
    "is_phase4a_advisory_router_enabled",
    "maybe_emit_phase4a_advisory_decision",
    "persist_advisory_decision",
    "read_last_advisory_decision",
]
