import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.db import (
    SessionLocal,
    Base,
    engine,
    ensure_brain_v4_p1_trace_columns,
    ensure_learning_artifact_governance_columns,
    ensure_positions_thesis_columns,
    ensure_trades_brain_cycle_id_column,
    ensure_trades_decision_trace_id_column,
    ensure_trades_risk_metadata_columns,
    ensure_trades_execution_kpi_json_column,
)

try:
    import core.brain.models  # noqa: F401
    import core.brain.p2_models  # noqa: F401
except ImportError:
    pass
from core.portfolio.models import Portfolio, Position, Trade, DailySnapshot
from core.reporting.models import DailyReport
from core.journal.models import JournalEntry
from core.recommendation.engine import RecommendationEngine
from core.reflection.engine import ReflectionEngine
from core.analytics.metrics import compute_metrics
from core.watchlist import get_effective_execution_watchlist, get_watchlist, set_watchlist

try:
    from core.universe.config_load import universe_engine_enabled
    from core.universe.service import read_universe_snapshot
    from core.universe.watchlist_manager import get_manual_symbols_for_ui, save_manual_symbols_as_entries
except Exception:
    def universe_engine_enabled() -> bool:
        return False

    def read_universe_snapshot():
        return None

    def get_manual_symbols_for_ui():
        return get_watchlist()

    def save_manual_symbols_as_entries(_symbols, default_mode: str = "always_include") -> None:
        pass
try:
    from core.market_data.client import get_market_client, get_quotes_with_fallback, get_klines_1h, get_klines_5m
except ImportError:
    from core.market_data.client import CoinMarketCapClient
    def get_market_client():
        return CoinMarketCapClient()
from core.regime.detector import derive_regime
from core.strategies.implementations import build_strategy_set
from core.risk.daily_r import MIN_RISK_USD_FOR_R_AGGREGATION, sum_daily_realized_r_from_trades
from core.risk.trade_r_metrics import planned_r_multiple
from core.risk.candidate_quality import load_candidate_quality_config
from core.profit.volatility_guard import check_volatility_guard
from core.profit.profit_config_resolve import load_profit_config_resolved
from core.observability.guardrail_row import dashboard_candidate_guardrail_row, row_from_decision_event
from core.profit.position_sizer import get_confidence_multiplier, get_regime_score
from core.profit.strategy_weight_engine import compute_strategy_weights, get_strategy_weight
from core.config import (
    settings,
    get_effective_enable_live_binance_futures,
    get_effective_binance_futures_testnet,
    save_dashboard_overrides,
    get_effective_kill_switch_enabled,
    get_effective_kill_switch_r_threshold,
    save_kill_switch,
    get_effective_max_consecutive_loss_stop,
    save_max_consecutive_loss_stop,
    get_effective_single_strategy_mode,
    save_single_strategy_mode,
    get_dashboard_overrides_path,
    load_dashboard_overrides,
)
from core.orchestration.runtime_strategy_governance import load_runtime_strategy_governance
from core.signals.analysis import build_entry_analysis_from_dict
from core.observability.decision_log_tail import tail_decision_log_entries
from core.execution import get_execution_backend
from core.risk.execution_kpi import copy_execution_kpi_open_to_close
from core.orchestration.cycle import SimulationCycle
from core.portfolio.capital_split import normalize_bucket
from core.discovery.mr_scout import (
    load_mr_opportunity_config,
    scan_mr_candidates,
    watchlist_mr_fitness,
)
from datetime import date, datetime, time, timedelta, timezone

Base.metadata.create_all(bind=engine)
try:
    from core.db import (
        ensure_journal_tp_sl_explanation_column,
        ensure_positions_hedge_column,
        ensure_positions_entry_regime_column,
        ensure_positions_capital_bucket_column,
        ensure_positions_initial_stop_loss_column,
        ensure_trades_capital_bucket_column,
        ensure_journal_capital_bucket_column,
        ensure_journal_setup_hedge_columns,
    )
    ensure_journal_tp_sl_explanation_column()
    ensure_positions_hedge_column()
    ensure_positions_entry_regime_column()
    ensure_positions_capital_bucket_column()
    ensure_positions_initial_stop_loss_column()
    ensure_trades_capital_bucket_column()
    ensure_journal_capital_bucket_column()
    ensure_journal_setup_hedge_columns()
    ensure_trades_brain_cycle_id_column()
    ensure_trades_decision_trace_id_column()
    ensure_trades_risk_metadata_columns()
    ensure_trades_execution_kpi_json_column()
    ensure_brain_v4_p1_trace_columns()
    ensure_positions_thesis_columns()
    ensure_learning_artifact_governance_columns()
except Exception:
    pass

st.set_page_config(page_title="Trading Lab Pro", layout="wide")
st.title("Trading Lab Pro Dashboard")

_runtime_snap = None
try:
    with SessionLocal() as _db_snap:
        from core.runtime_effective_snapshot import compute_runtime_effective_snapshot

        _runtime_snap = compute_runtime_effective_snapshot(_db_snap)
except Exception:
    _runtime_snap = None

st.subheader("Effective runtime config (đồng bộ Worker)")
if _runtime_snap and _runtime_snap.get("table_rows"):
    st.dataframe(
        pd.DataFrame(_runtime_snap["table_rows"]),
        hide_index=True,
        width="stretch",
    )
    st.caption(_runtime_snap.get("caption", ""))
else:
    st.caption("Không tạo được snapshot (kiểm tra DB / import `core.runtime_effective_snapshot`).")
st.divider()

# ---- Sidebar: Watchlist & Auto-refresh ----
_universe_v9 = bool(universe_engine_enabled())
with st.sidebar:
    st.subheader("Watchlist (token theo dõi)")
    if _universe_v9:
        st.caption(
            "**Universe v9:** manual chính = `data/manual_watchlist_overrides.json`. "
            "`storage/watchlist.txt` vẫn được mirror khi Lưu (legacy/import). "
            "Danh sách **thực thi** = `data/universe_snapshot.json` (worker refresh ~3 phút)."
        )
    watchlist_str = st.text_area(
        "Symbols (cách nhau bởi dấu phẩy)",
        value=", ".join(get_manual_symbols_for_ui() if _universe_v9 else get_watchlist()),
        height=100,
        key="watchlist_input",
    )
    if st.button("Lưu watchlist"):
        syms = [s.strip().upper() for s in watchlist_str.replace(",", " ").split() if s.strip()]
        if syms:
            if _universe_v9:
                save_manual_symbols_as_entries(syms, default_mode="always_include")
            set_watchlist(syms)
            st.success("Đã lưu. Worker sẽ dùng danh sách này (v9: chờ refresh snapshot để execution đồng bộ).")
        else:
            st.warning("Nhập ít nhất 1 symbol.")
    st.caption("Ví dụ: BTC, ETH, SOL, BNB")
    mr_cfg = load_mr_opportunity_config()
    _single_mode_now = (get_effective_single_strategy_mode() or "").strip()
    mr_dynamic_enabled = False
    if _single_mode_now == "mean_reversion":
        mr_dynamic_enabled = st.checkbox(
            "MR-only: dùng dynamic watchlist shortlist",
            value=bool(mr_cfg.get("dynamic_watchlist_when_mr_only", True)),
            key="mr_dynamic_watchlist_mode",
            disabled=_universe_v9,
            help=(
                "Khi bật, Dashboard sẽ dùng thêm shortlist MR từ scanner top-volume để phát hiện cơ hội phù hợp MR-only."
                + (" **Tắt khi Universe v9:** execution chỉ từ snapshot merge." if _universe_v9 else "")
            ),
        )
    st.divider()
    auto_refresh = st.number_input("Tự động refresh (giây). 10 = lấy dữ liệu 10s/lần, 0 = tắt.", min_value=0, value=10, step=5)
    st.divider()
    st.subheader("Cấu hình đánh thật Binance")
    saved_enable = get_effective_enable_live_binance_futures()
    saved_testnet = get_effective_binance_futures_testnet()
    enable_live = st.checkbox(
        "Bật đánh lệnh thật Binance Futures (USD-M)",
        value=saved_enable,
        key="binance_live_enable",
        help="Khi bật, Worker sẽ đặt lệnh thật kèm TP/SL trên Binance. Cần BINANCE_API_KEY và BINANCE_API_SECRET trong .env.",
    )
    use_testnet = st.checkbox(
        "Dùng Testnet (khuyến nghị thử trước)",
        value=saved_testnet,
        key="binance_testnet",
        help="Testnet = không dùng tiền thật. Tắt = sàn thật (mainnet).",
    )
    has_unsaved = enable_live != saved_enable or use_testnet != saved_testnet
    if has_unsaved:
        st.warning("⚠️ **Thay đổi chưa lưu.** Worker vẫn đang dùng cấu hình cũ. Bấm **Lưu cấu hình đánh thật** bên dưới để áp dụng (tắt/bật đánh thật mới có hiệu lực).")
    if st.button("Lưu cấu hình đánh thật", key="save_binance_config"):
        save_dashboard_overrides(enable_live, use_testnet)
        st.success("Đã lưu. Worker lần chạy tiếp theo sẽ dùng cấu hình mới (Paper nếu tắt, Binance nếu bật).")
        st.rerun()
    st.divider()
    st.subheader("Dừng trade khi lỗ trong ngày (Kill switch v5)")
    kill_switch_saved = get_effective_kill_switch_enabled()
    kill_switch_r_saved = get_effective_kill_switch_r_threshold()
    kill_switch_enable = st.checkbox(
        "Bật dừng trade khi lỗ trong ngày đạt ngưỡng -R",
        value=kill_switch_saved,
        key="kill_switch_enable",
        help="Khi bật: nếu tổng R thua trong ngày (từ các lệnh đã đóng) <= -R, Worker sẽ không mở lệnh mới đến hết ngày.",
    )
    kill_switch_r = st.number_input(
        "Ngưỡng R (vd 3 = dừng khi lỗ -3R/ngày)",
        min_value=0.5,
        max_value=10_000.0,
        value=float(kill_switch_r_saved),
        step=0.5,
        key="kill_switch_r",
        help="Trần trên form 10 000 R (trước đây 20 chỉ là giới hạn UI). Lưu xong Worker dùng đúng số đã lưu.",
    )
    kill_switch_unsaved = kill_switch_enable != kill_switch_saved or abs(kill_switch_r - kill_switch_r_saved) > 0.01
    if kill_switch_unsaved:
        st.caption("Thay đổi Kill switch chưa lưu. Bấm **Lưu Kill switch** để áp dụng.")
    if st.button("Lưu Kill switch", key="save_kill_switch"):
        save_kill_switch(kill_switch_enable, kill_switch_r)
        st.success("Đã lưu. Worker sẽ dùng ngưỡng này khi đánh giá mở lệnh mới.")
        st.rerun()
    _ov_ks = load_dashboard_overrides()
    _ks_thr_note = (
        "`kill_switch_r_threshold` trong file"
        if "kill_switch_r_threshold" in _ov_ks
        else "mặc định 3.0 (chưa có key trong file — lưu một lần để ghi vào file)"
    )
    st.caption(
        f"**Đã lưu — Worker/Risk dùng đúng giá trị này:** Kill switch **{'BẬT' if kill_switch_saved else 'TẮT'}**, "
        f"ngưỡng **-{kill_switch_r_saved} R/ngày**. Nguồn: `dashboard_overrides.json` "
        f"(`kill_switch_enabled` {'có trong file' if 'kill_switch_enabled' in _ov_ks else 'thiếu → mặc định tắt'}; {_ks_thr_note}). "
        "**Runtime:** `core.risk.engine` chỉ đọc `get_effective_kill_switch_*()` từ overrides này — không lấy từ `profit.active.json` hay file khác."
    )
    if (not kill_switch_saved) and float(kill_switch_r_saved) > 0:
        st.warning(
            "Ngưỡng R đã cấu hình nhưng kill switch đang **TẮT** — Worker **không** chặn mở lệnh theo daily R cho đến khi bật."
        )
        if st.button("Bật Kill switch ngay", key="enable_kill_switch_now"):
            save_kill_switch(True, float(kill_switch_r_saved))
            st.success("Đã bật Kill switch theo threshold hiện tại.")
            st.rerun()
    if float(kill_switch_r_saved) > 20:
        st.warning("Ngưỡng kill switch đang quá cao so với tài khoản ~1000 USDT. Khuyến nghị 2R-4R.")
    # Trạng thái: đang lỗ bao nhiêu R, còn bao nhiêu đến giới hạn chặn
    daily_r = 0.0
    daily_close_pnl_usd = 0.0
    try:
        with SessionLocal() as _db:
            portfolio = _db.scalar(select(Portfolio).where(Portfolio.name == "Paper Portfolio"))
            if portfolio:
                today_start = datetime.combine(date.today(), time.min)
                today_end = today_start + timedelta(days=1)
                closed_today = list(_db.scalars(select(Trade).where(
                    Trade.portfolio_id == portfolio.id,
                    Trade.action == "close",
                    Trade.created_at >= today_start,
                    Trade.created_at < today_end,
                )))
                daily_r = sum_daily_realized_r_from_trades(closed_today)
                daily_close_pnl_usd = round(sum(float(t.pnl_usd or 0) for t in closed_today), 2)
    except Exception:
        daily_r = 0.0
        daily_close_pnl_usd = 0.0
    threshold = float(kill_switch_r_saved)
    limit_r = -threshold
    # Số R lỗ thêm (dương) thì chạm ngưỡng chặn
    remaining_to_limit = abs(limit_r - daily_r) if daily_r > limit_r else 0.0
    st.markdown("**Trạng thái hôm nay:**")
    c_r, c_usd = st.columns(2)
    with c_r:
        st.metric(
            "Tổng R đã thực hiện (lệnh đóng)",
            f"{daily_r:+.2f} R",
            help=(
                "Cộng dồn **PnL USD ÷ risk USD** từng lệnh **đóng hết** (action=close) trong ngày theo calendar server. "
                f"Risk trên lệnh đóng dùng **SL ban đầu** (`initial_stop_loss`) nếu có — tránh R phình khi đã trailing SL về sát giá. "
                f"Bỏ qua lệnh có risk < {MIN_RISK_USD_FOR_R_AGGREGATION} USD."
            ),
        )
    with c_usd:
        st.metric(
            "Tổng PnL đã chốt hôm nay (USD)",
            f"{daily_close_pnl_usd:+,.2f} USD",
            help="Cộng `pnl_usd` của các lệnh đóng hết trong ngày — đây mới là ‘lỗ/lãi bao nhiêu tiền’ đã chốt.",
        )
    if abs(daily_r) > 100:
        st.caption("⚠️ Giá trị R rất lớn — có thể do vài lệnh có risk_usd quá nhỏ trong DB hoặc dữ liệu cũ trước khi có initial_stop_loss. Nên kiểm tra bảng trades đóng.")
    if kill_switch_saved and threshold > 0:
        if daily_r <= limit_r:
            st.warning(f"Đã chạm ngưỡng chặn (**{daily_r:+.2f} R** ≤ **{limit_r:.1f} R**). Worker **sẽ không mở lệnh mới** đến hết ngày.")
        else:
            st.info(f"Còn **{remaining_to_limit:.2f} R** nữa là đến ngưỡng chặn (**{limit_r:.1f} R**). Lỗ thêm {remaining_to_limit:.2f} R thì bị chặn.")
    st.caption("v5: Giảm rủi ro — dừng mở lệnh khi lỗ trong ngày đạt -R.")
    with st.expander("Cấu hình runtime hiệu lực (Worker đọc cùng nguồn)", expanded=False):
        _ov = get_dashboard_overrides_path()
        _ov_mtime = ""
        try:
            if _ov.exists():
                _ov_mtime = datetime.fromtimestamp(_ov.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
        except OSError:
            pass
        st.json({
            "dashboard_overrides_file": str(_ov),
            "dashboard_overrides_mtime_utc": _ov_mtime or None,
            "kill_switch_enabled": get_effective_kill_switch_enabled(),
            "kill_switch_r_threshold": get_effective_kill_switch_r_threshold(),
            "single_strategy_mode": get_effective_single_strategy_mode() or None,
            "enable_live_binance_futures": get_effective_enable_live_binance_futures(),
            "binance_futures_testnet": get_effective_binance_futures_testnet(),
            "strategy_runtime_governance": load_runtime_strategy_governance(),
        })
        st.caption(
            "Kill switch / single_strategy / Binance: `dashboard_overrides.json`. "
            "Strategy governance: `config/strategy_runtime_governance.v1.json` (Worker reload mỗi cycle)."
        )
    st.divider()
    st.subheader("Consecutive loss stop (v5)")
    consec_saved = get_effective_max_consecutive_loss_stop()
    consec_n = st.number_input("Dừng mở lệnh sau N lệnh thua liên tiếp (0 = tắt)", min_value=0, max_value=10, value=consec_saved, key="consec_loss_n")
    if consec_n != consec_saved and st.button("Lưu Consecutive loss", key="save_consec"):
        save_max_consecutive_loss_stop(int(consec_n))
        st.rerun()
    if consec_saved > 0:
        st.caption(f"Hiện tại: dừng sau **{consec_saved}** lệnh thua liên tiếp.")
    st.divider()
    st.subheader("Chỉ 1 strategy (v5)")
    single_saved = get_effective_single_strategy_mode()
    strategy_names = ["trend_following", "breakout_momentum", "mean_reversion", "liquidity_sweep_reversal"]
    single_choice = st.selectbox(
        "Chỉ chạy 1 strategy (để thu 50–100 lệnh rồi phân tích)",
        options=[""] + strategy_names,
        index=(strategy_names.index(single_saved) + 1) if single_saved in strategy_names else 0,
        format_func=lambda x: "(Tất cả)" if x == "" else x,
        key="single_strategy_select",
    )
    if single_choice != single_saved and st.button("Lưu Single strategy", key="save_single"):
        save_single_strategy_mode(single_choice or "")
        st.rerun()
    if single_saved:
        st.caption(f"Hiện tại: chỉ chạy **{single_saved}**.")
    if st.button("Kiểm tra kết nối Binance", key="test_binance_connection"):
        from core.execution.binance_futures import BinanceFuturesExecutor
        ok, msg = BinanceFuturesExecutor.test_connection(use_testnet=get_effective_binance_futures_testnet())
        if ok:
            st.success(msg)
        else:
            st.error(msg)
    st.caption("API Key / Secret vẫn cấu hình trong file .env. **Cấu hình chỉ có hiệu lực sau khi bấm «Lưu cấu hình đánh thật»** — Worker đọc mỗi cycle, không cần khởi động lại.")
    # Hiển thị backend thực sự đang dùng (có thể khác checkbox nếu thiếu key/secret)
    _has_binance_creds = bool((getattr(settings, "binance_api_key", None) or "").strip() and (getattr(settings, "binance_api_secret", None) or "").strip())
    _backend_binance = get_effective_enable_live_binance_futures() and _has_binance_creds
    if _backend_binance:
        st.success("**Backend hiện tại: Binance Futures (lệnh thật).** Worker tự chạy cycle mỗi vài giây → tạo lệnh khi có tín hiệu và risk cho phép.")
    elif enable_live and not _has_binance_creds:
        st.warning("Đã bật đánh thật nhưng chưa cấu hình **BINANCE_API_KEY** / **BINANCE_API_SECRET** trong .env → đang dùng **Paper**, không tạo lệnh trên sàn.")
    if enable_live and _has_binance_creds:
        st.markdown("**Xem lệnh:** Testnet ✓ → [testnet.binancefuture.com](https://testnet.binancefuture.com) | Testnet ✗ → [binance.com/futures](https://www.binance.com/vi/futures).")
    with st.expander("Kiểm tra điều kiện lệnh Binance"):
        _enable = get_effective_enable_live_binance_futures()
        _key = bool((getattr(settings, "binance_api_key", None) or "").strip())
        _secret = bool((getattr(settings, "binance_api_secret", None) or "").strip())
        _be = get_execution_backend()
        _is_binance = type(_be).__name__ == "BinanceFuturesExecutor"
        st.markdown("| Điều kiện | Trạng thái |")
        st.markdown("|-----------|------------|")
        st.markdown(f"| Bật đánh thật (enable_live) | {'Có' if _enable else 'Không'} |")
        st.markdown(f"| BINANCE_API_KEY | {'Đã cấu hình' if _key else 'Chưa cấu hình'} |")
        st.markdown(f"| BINANCE_API_SECRET | {'Đã cấu hình' if _secret else 'Chưa cấu hình'} |")
        if _is_binance:
            _testnet = getattr(_be, "base_url", "") and "testnet" in getattr(_be, "base_url", "")
            st.markdown(f"| Backend thực tế | Binance Futures ({'Testnet' if _testnet else 'Mainnet'}) |")
        else:
            st.markdown("| Backend thực tế | **Paper** (không tạo lệnh trên sàn) |")
        try:
            with SessionLocal() as _db:
                from core.portfolio.models import Position, Trade
                _open_count = _db.query(Position).filter(Position.is_open == True).count()
                _today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
                _daily = _db.query(Trade).filter(Trade.action == "close", Trade.created_at >= _today_start).all()
                _daily_pnl = sum(t.pnl_usd for t in _daily)
        except Exception:
            _open_count = 0
            _daily_pnl = 0.0
        _mc_eff = (
            int(_runtime_snap["max_concurrent_trades_effective"])
            if _runtime_snap and _runtime_snap.get("max_concurrent_trades_effective") is not None
            else int(settings.max_concurrent_trades)
        )
        st.markdown(f"| Lệnh đang mở / Slot tối đa (hiệu lực) | {_open_count} / {_mc_eff} |")
        st.markdown(f"| Lỗ đã chốt trong ngày (USD) | {_daily_pnl:,.2f} |")
        st.caption("Worker tạo lệnh khi: Backend = Binance, còn slot, chưa vượt giới hạn lỗ ngày, có tín hiệu; cùng symbol chỉ vào thêm nếu MAX_POSITIONS_PER_SYMBOL≥2 và giá còn trong vùng đẹp.")
    leverage = max(1, min(125, getattr(settings, "binance_futures_leverage", 20)))
    st.markdown(f"**Đòn bẩy:** {leverage}x (chỉnh trong .env: `BINANCE_FUTURES_LEVERAGE={leverage}`)")
    use_ts = getattr(settings, "binance_use_trailing_stop", False)
    st.caption(f"**Trailing Stop:** {'Bật' if use_ts else 'Tắt'} (BINANCE_USE_TRAILING_STOP, BINANCE_TRAILING_CALLBACK_PCT, BINANCE_TRAILING_ONLY_MOMENTUM trong .env). Khi bật + regime high_momentum → dùng Trailing thay TP cố định.")
    st.divider()
    st.subheader("Giới hạn lệnh / Giới hạn thua")
    _mc_side = (
        int(_runtime_snap["max_concurrent_trades_effective"])
        if _runtime_snap and _runtime_snap.get("max_concurrent_trades_effective") is not None
        else int(settings.max_concurrent_trades)
    )
    st.markdown(
        f"**Số lệnh tối đa:** .env = {settings.max_concurrent_trades} — **hiệu lực (min với bot_edge)** = {_mc_side}"
    )
    max_per_sym = getattr(settings, "max_positions_per_symbol", 1)
    st.markdown(f"**Số lệnh tối đa / 1 symbol:** {max_per_sym}" + (" (có thể vào thêm khi giá còn trong vùng đẹp)" if max_per_sym >= 2 else " (không vào thêm cùng symbol)"))
    st.markdown(f"**Giới hạn lỗ trong ngày:** {settings.max_daily_loss_pct*100:.0f}% (≈ {settings.default_capital_usd * settings.max_daily_loss_pct:.0f} USD)")
    max_hold = getattr(settings, "max_hold_hours", 0) or 0
    risk_off_close = getattr(settings, "proactive_close_if_risk_off", False)
    st.caption(f"**Đóng chủ động:** Giữ tối đa {max_hold}h (MAX_HOLD_HOURS); đóng long khi risk_off: {'Có' if risk_off_close else 'Không'} (PROACTIVE_CLOSE_IF_RISK_OFF).")
    st.markdown(f"**Risk mỗi lệnh:** {settings.default_risk_pct*100:.0f}%")
    st.markdown(f"**Vốn mặc định:** {settings.default_capital_usd:.0f} USD")
    with st.expander("Chỉnh ở đâu?"):
        st.markdown("""
Các giới hạn này đọc từ **file `.env`** trong thư mục dự án. Để thay đổi:

1. Mở file **`.env`** (cùng thư mục với `run_all.bat`).
2. Sửa các dòng:
   - `MAX_CONCURRENT_TRADES=3` → số lệnh tối đa mở cùng lúc
   - `MAX_POSITIONS_PER_SYMBOL=1` → tối đa 1 lệnh/symbol (đặt 2 để cho phép vào thêm lệnh khi giá còn trong vùng đẹp)
   - `ENTRY_ZONE_PCT=0.005` → vùng giá đẹp = entry ± 0.5% (khi vào thêm cùng symbol)
   - `ADD_ONLY_DIFFERENT_STRATEGY=true` → chỉ thêm lệnh nếu tín hiệu từ chiến lược khác (tránh trùng thesis)
   - `MIN_ADD_DISTANCE_PCT=0.003` → khoảng cách tối thiểu 0.3% với entry lệnh cũ (tránh hai lệnh cùng mức)
   - `MAX_HOLD_HOURS=0` → 0 = tắt. >0 = đóng chủ động mọi vị thế giữ quá N giờ (trước thời hạn TP/SL).
   - `PROACTIVE_CLOSE_IF_RISK_OFF=false` → bật true để đóng long khi regime risk_off (giảm rủi ro).
   - `MAX_DAILY_LOSS_PCT=0.03` → 3% = giới hạn lỗ trong ngày (0.03 = 3%)
   - `DEFAULT_RISK_PCT=0.01` → 1% risk mỗi lệnh
   - `DEFAULT_CAPITAL_USD=1000` → vốn giả lập
3. **Lưu file** rồi **khởi động lại** Worker và API (đóng cửa sổ và chạy lại `run_all.bat` hoặc worker/API).

Dashboard không cho sửa trực tiếp để tránh nhầm lẫn; mọi thay đổi qua `.env` để dễ kiểm soát và backup.
        """)

# ---- Fetch current prices for watchlist (unrealized PnL & signals) ----
watchlist_ctx = get_effective_execution_watchlist()
watchlist = list(watchlist_ctx.get("manual_watchlist") or [])
mr_dynamic_symbols = list(watchlist_ctx.get("dynamic_shortlist") or [])
active_watchlist = list(watchlist_ctx.get("effective_watchlist") or watchlist)
if _universe_v9:
    with st.expander("Universe Engine (v9) — snapshot thực thi", expanded=False):
        snap = read_universe_snapshot()
        if watchlist_ctx.get("universe_snapshot_stale"):
            st.warning(
                f"Snapshot **cũ** (~{watchlist_ctx.get('universe_snapshot_age_seconds')}s). "
                "Kiểm tra worker hoặc tăng tần suất refresh."
            )
        if watchlist_ctx.get("universe_degraded"):
            st.warning(
                "Snapshot **degraded** — có thể đang fallback manual. "
                f"Lý do: `{watchlist_ctx.get('universe_degraded_reasons')}`"
            )
        if snap:
            st.caption(
                f"Cập nhật unix: `{snap.get('updated_at_unix')}` | degraded: `{snap.get('degraded')}` | "
                f"schema v{snap.get('version', 1)}"
            )
            summ = snap.get("universe_summary") or {}
            if summ:
                st.markdown("**Universe summary**")
                st.info(
                    f"**Strategy scope:** `{summ.get('runtime_strategy_scope_mode', '—')}` — "
                    f"single_mode_active={summ.get('single_strategy_mode_active')} | "
                    f"strategies_evaluated={summ.get('strategies_evaluated_count', '—')} | "
                    f"passing_any_strategy={summ.get('dynamic_candidates_passing_any_strategy_n', '—')} | "
                    f"filtered_by_scope (deep scan, không đạt ngưỡng strategy đang chấm)="
                    f"{summ.get('dynamic_candidates_filtered_by_scope_count', '—')}"
                )
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("PERP (exchangeInfo)", summ.get("perpetual_symbols_count", "—"))
                c2.metric("Eligible vol", summ.get("eligible_liquidity_count", "—"))
                c3.metric("Deep 1h scanned", summ.get("scored_symbols_n", "—"))
                c4.metric("Rate degrade lvl", summ.get("degrade_level", "—"))
                st.caption(
                    f"pre_rank_pool={summ.get('pre_rank_pool_size')} | klines_ok={summ.get('klines_fetched')} | "
                    f"kline_fail_frac={summ.get('kline_fail_fraction')}"
                )
            ht = snap.get("http_telemetry") or {}
            if ht:
                st.markdown("**HTTP telemetry (Binance)**")
                st.json(ht)
            ssl = snap.get("strategy_shortlists") or {}
            if ssl and any(ssl.values()):
                st.markdown("**Dynamic shortlist theo strategy**")
                ss_cols = st.columns(min(4, max(1, len([k for k, v in ssl.items() if v]))))
                idx = 0
                for strat, syms in ssl.items():
                    if not syms:
                        continue
                    with ss_cols[idx % len(ss_cols)]:
                        st.caption(strat)
                        st.write(", ".join(syms[:12]) + ("…" if len(syms) > 12 else ""))
                    idx += 1
            st.markdown("**Execution (final)**")
            st.dataframe(
                pd.DataFrame(snap.get("execution_details") or []),
                hide_index=True,
                width="stretch",
            )
            st.caption("execution_symbols (worker cycle): " + ", ".join(snap.get("execution_symbols") or []))
            exc = snap.get("excluded_samples") or []
            if exc:
                with st.expander("Excluded / skip samples", expanded=False):
                    st.dataframe(pd.DataFrame(exc), hide_index=True, width="stretch")
            rb = snap.get("rate_budget") or {}
            if rb:
                st.caption(f"rate_budget: `{rb}`")
            st.caption("Chế độ ghim từng symbol: sửa `data/manual_watchlist_overrides.json` (`always_include` / `prefer_include` / `normal`).")
            try:
                from core.universe.acceptance_metrics import rollup_acceptance_window

                st.markdown("**Acceptance KPI (JSONL rollup)**")
                a24 = rollup_acceptance_window(hours=24)
                a7 = rollup_acceptance_window(hours=168)
                ca, cb = st.columns(2)
                with ca:
                    st.caption("24h")
                    st.json(a24)
                with cb:
                    st.caption("7d")
                    st.json(a7)
                st.caption("Nguồn: `data/universe_acceptance_events.jsonl` (worker ghi mỗi cycle + mỗi universe refresh).")
            except Exception:
                st.caption("Không đọc được acceptance rollup.")
        else:
            st.warning("Chưa có `data/universe_snapshot.json` — khởi động worker hoặc chờ job refresh.")
st.subheader("Token opportunity scanner — Universe health & funnel")
st.caption(
    "Audit pipeline: Binance universe → liquidity → deep scan → strategy fit → shortlist → "
    "`execution_symbols` → cycle raw_candidates → signals_fired → entry. **Chỉ observability** — "
    "CLI: `python scripts/report_token_opportunity_scanner_health.py` | Doc: `docs/v9/token_opportunity_scanner_health.md`."
)
try:
    from core.observability.token_opportunity_scanner_health import build_token_opportunity_scanner_health_report

    _tos_rep = build_token_opportunity_scanner_health_report()
    _sc = _tos_rep.get("scenario_flags") or {}
    h1, h2, h3, h4, h5 = st.columns(5)
    h1.metric(
        "Universe engine",
        "ON" if _tos_rep.get("universe_engine_enabled") else "OFF",
    )
    h2.metric(
        "Snapshot OK",
        "yes" if _tos_rep.get("snapshot_execution_ok") else "no",
        delta=f"age {_tos_rep.get('snapshot_age_seconds')}s" if _tos_rep.get("snapshot_age_seconds") is not None else None,
    )
    h3.metric("Degraded", "yes" if _tos_rep.get("snapshot_degraded") else "no")
    _f = _tos_rep.get("funnel_from_snapshot") or {}
    h4.metric("Eligible (snap)", _f.get("eligible_liquidity_count") if _f.get("eligible_liquidity_count") is not None else "—")
    h5.metric("Exec symbols", _f.get("execution_symbols_n") if _f.get("execution_symbols_n") is not None else "—")
    try:
        from core.observability.execution_funnel_report import build_execution_funnel_report

        _ef = build_execution_funnel_report(window_hours=24.0)
        _fs = _ef.get("funnel_sums") or {}
        st.markdown("**Execution — funnel rollup (24h, từ `cycle_execution_summary`)**")
        ef1, ef2, ef3, ef4, ef5 = st.columns(5)
        ef1.metric("Σ candidate rows", int(_fs.get("sum_candidate_rows_after_strategy_filter") or 0))
        ef2.metric("Σ signals fired", int(_fs.get("sum_signals_fired_count") or 0))
        ef3.metric("Σ opened", int(_fs.get("sum_opened_count") or 0))
        _pct = _fs.get("signal_to_open_pct")
        ef4.metric("Signal→open %", f"{float(_pct):.2f}%" if _pct is not None else "—")
        ef5.metric("Cycles sig>0, open=0", int(_ef.get("cycles_signals_gt_zero_opens_zero") or 0))
        _kpi = _ef.get("kpi_snapshot") or {}
        st.markdown("**Execution KPI (từ `entry_opened.execution_kpi` + cycle rollup)**")
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Strict opens", int(_kpi.get("strict_open_count") or 0))
        k2.metric("Soft opens", int(_kpi.get("soft_open_count") or 0))
        k3.metric("Open + CD bypass", int(_kpi.get("cooldown_bypass_open_count") or 0))
        k4.metric("Open + rescue", int(_kpi.get("tradability_rescue_open_count") or 0))
        _ep_on = _ef.get("execution_policy_enabled")
        k5.metric("Policy enabled", "yes" if _ep_on is True else ("no" if _ep_on is False else "—"))
        _ts = _ef.get("telemetry_sanity") or {}
        _tsi = _ts.get("issues") or []
        if _tsi:
            st.warning("**Telemetry sanity**\n\n" + "\n".join(f"- {x}" for x in _tsi))
        _stage_tbl = _ef.get("top_entry_reject_by_blocking_stage") or []
        _gs = _ef.get("entry_gate_soft_fail") or {}
        if _stage_tbl:
            st.caption("Top `entry_rejected` theo blocking stage (v10 / taxonomy fallback)")
            st.dataframe(pd.DataFrame(_stage_tbl), hide_index=True, width="stretch")
        if _gs.get("by_stage") or _gs.get("top_reason_codes"):
            st.caption("`entry_gate_soft_fail` — theo stage / reason")
            g1, g2 = st.columns(2)
            with g1:
                st.dataframe(pd.DataFrame(_gs.get("by_stage") or []), hide_index=True, width="stretch")
            with g2:
                st.dataframe(pd.DataFrame(_gs.get("top_reason_codes") or []), hide_index=True, width="stretch")
        _ept = _ef.get("execution_policy_telemetry") or {}
        st.caption(
            f"execution_policy_trace: soft={_ept.get('soft_pass_entry_timing_n', 0)} | "
            f"rescue={_ept.get('pre_brain_rescue_n', 0)} | "
            f"cooldown_bypass={_ept.get('cooldown_bypass_n', 0)}"
        )
        _epa = _ef.get("execution_policy_activation_rollups") or {}
        _cd_fn = _epa.get("cooldown_funnel") or {}
        _trd = _epa.get("tier_resolver_diagnostics") or {}
        _trd_n = int((_trd.get("tier_resolver_input_coverage") or {}).get("events_n") or 0)
        if _epa.get("tier_resolved_counts") or _epa.get("soft_pass_eval", {}).get("attempted_n") or _trd_n > 0:
            st.markdown("**Execution policy — activation diagnostics (24h, `execution_policy_activation`)**")
            _s = _epa.get("soft_pass_eval") or {}
            _c = _epa.get("cooldown_bypass_eval") or {}
            epa1, epa2, epa3, epa4 = st.columns(4)
            epa1.metric("Tier events (resolved)", sum(x.get("count", 0) for x in (_epa.get("tier_resolved_counts") or [])))
            epa2.metric("Soft-pass eval attempted", int(_s.get("attempted_n") or 0))
            epa3.metric("Soft-pass applied", int(_s.get("applied_n") or 0))
            epa4.metric("Cooldown hit (wall)", int(_cd_fn.get("cooldown_hit_n") or 0))
            epb1, epb2, epb3, epb4 = st.columns(4)
            epb1.metric("CD bypass eval attempted", int(_c.get("attempted_n") or 0))
            epb2.metric("CD bypass applied", int(_c.get("applied_n") or 0))
            epb3.metric("CD bypass opened", int(_cd_fn.get("cooldown_bypass_opened_n") or 0))
            epb4.metric("CD hit, planned_r None", int(_cd_fn.get("cooldown_hit_with_planned_r_none_n") or 0))
            epb5, epb6 = st.columns(2)
            epb5.metric("CD eval denied, pr None", int(_epa.get("cooldown_bypass_eval_denied_with_planned_r_none_n") or 0))
            epb6.metric("Tier resolved, pr None", int(_epa.get("tier_resolved_with_planned_r_none_n") or 0))
            with st.expander("Activation rollups — tables", expanded=False):
                if _epa.get("tier_resolved_counts"):
                    st.caption("Tier distribution (`phase=tier_resolved`)")
                    st.dataframe(pd.DataFrame(_epa["tier_resolved_counts"]), hide_index=True, width="stretch")
                if _s.get("denied_by_reason"):
                    st.caption("Soft-pass denied by reason")
                    st.dataframe(pd.DataFrame(_s["denied_by_reason"]), hide_index=True, width="stretch")
                if _c.get("denied_by_reason"):
                    st.caption("Cooldown bypass eval denied by reason")
                    st.dataframe(pd.DataFrame(_c["denied_by_reason"]), hide_index=True, width="stretch")
                if _epa.get("entry_rejected_entry_cooldown_bypass_denial"):
                    st.caption("`ENTRY_COOLDOWN` rejects — `cooldown_bypass_denial_reason` (post-bypass fail)")
                    st.dataframe(
                        pd.DataFrame(_epa["entry_rejected_entry_cooldown_bypass_denial"]),
                        hide_index=True,
                        width="stretch",
                    )
                if _epa.get("pre_brain_tradability_guard_by_tier"):
                    st.caption("`PRE_BRAIN_TRADABILITY_GUARD` by `execution_priority_tier`")
                    st.dataframe(
                        pd.DataFrame(_epa["pre_brain_tradability_guard_by_tier"]),
                        hide_index=True,
                        width="stretch",
                    )
            with st.expander("Resolved execution_policy config (loader + file stat)", expanded=False):
                st.json(_ef.get("execution_policy_resolved_config") or {})
            if _trd_n > 0:
                st.markdown("**Execution priority tier diagnostics (`phase=tier_resolver_eval`)**")
                t1, t2, t3 = st.columns(3)
                _by_t = {x.get("tier"): x.get("count", 0) for x in (_trd.get("by_resolved_tier") or [])}
                t1.metric("Resolver events", _trd_n)
                t2.metric("strong (resolver)", int(_by_t.get("strong") or 0))
                t3.metric("top_priority (resolver)", int(_by_t.get("top_priority") or 0))
                with st.expander("Tier resolver — histogram & funnels", expanded=False):
                    st.caption("Score distribution (effective_signal_score @ resolver)")
                    st.dataframe(pd.DataFrame(_trd.get("score_distribution") or []), hide_index=True, width="stretch")
                    c1, c2 = st.columns(2)
                    with c1:
                        st.caption("Top-priority funnel")
                        st.dataframe(
                            pd.DataFrame(
                                [{"metric": k, "value": v} for k, v in (_trd.get("top_priority_eligibility_funnel") or {}).items()]
                            ),
                            hide_index=True,
                            width="stretch",
                        )
                    with c2:
                        st.caption("Strong funnel")
                        st.dataframe(
                            pd.DataFrame(
                                [{"metric": k, "value": v} for k, v in (_trd.get("strong_eligibility_funnel") or {}).items()]
                            ),
                            hide_index=True,
                            width="stretch",
                        )
                    st.caption("Denied reasons (resolver / strong / top)")
                    d1, d2, d3 = st.columns(3)
                    with d1:
                        st.dataframe(pd.DataFrame(_trd.get("tier_resolver_denied_by_reason") or []), hide_index=True, width="stretch")
                    with d2:
                        st.dataframe(pd.DataFrame(_trd.get("strong_denied_by_reason") or []), hide_index=True, width="stretch")
                    with d3:
                        st.dataframe(pd.DataFrame(_trd.get("top_priority_denied_by_reason") or []), hide_index=True, width="stretch")
                    st.caption("Cross-tabs (strategy × tier, advisory_match × tier)")
                    x1, x2 = st.columns(2)
                    with x1:
                        st.dataframe(
                            pd.DataFrame(_trd.get("cross_tab_strategy_x_resolved_tier") or []),
                            hide_index=True,
                            width="stretch",
                        )
                    with x2:
                        st.dataframe(
                            pd.DataFrame(_trd.get("cross_tab_advisory_match_x_resolved_tier") or []),
                            hide_index=True,
                            width="stretch",
                        )
                    _nr = _trd.get("note_apply_opportunity_ranking")
                    if _nr:
                        st.caption(_nr)
        _dtab = _ef.get("execution_policy_diagnostic_tables") or {}
        if _dtab.get("tier_distribution"):
            st.markdown("**Execution policy — 6 bảng chẩn đoán (24h)**")
            st.caption("1) Tier distribution (total + by_strategy)")
            st.dataframe(pd.DataFrame(_dtab.get("tier_distribution") or []), hide_index=True, width="stretch")
            st.caption("2) Cooldown bypass denied_by_reason (canonical, gồm entry_rejected + bypass_eval)")
            st.dataframe(pd.DataFrame(_dtab.get("cooldown_bypass_denied_by_reason") or []), hide_index=True, width="stretch")
            st.caption("3) planned_r_multiple None breakdown")
            st.dataframe(pd.DataFrame(_dtab.get("planned_r_multiple_none_breakdown") or []), hide_index=True, width="stretch")
            st.caption("4) Soft-pass denied_by_reason (eval + path skip)")
            st.dataframe(pd.DataFrame(_dtab.get("soft_pass_denied_by_reason") or []), hide_index=True, width="stretch")
            st.caption("5) Pre-brain tradability guard by tier")
            st.dataframe(pd.DataFrame(_dtab.get("pre_brain_tradability_guard_by_tier") or []), hide_index=True, width="stretch")
            st.caption("6) Ranked-top / advisory rejects + tier distribution")
            st.dataframe(pd.DataFrame(_dtab.get("ranked_top_rejects_and_tiers") or []), hide_index=True, width="stretch")
            _n = _dtab.get("notes") or {}
            if _n.get("ranked_top_correlation"):
                st.caption(_n["ranked_top_correlation"])
        _al = _ef.get("system_alerts") or []
        if _al:
            st.error("**SYSTEM ALERT**\n\n" + "\n".join(f"- {x}" for x in _al))
        _sg = _ef.get("suggested_actions") or []
        if _sg:
            st.warning("**Gợi ý hành động**\n\n" + "\n".join(f"- {x}" for x in _sg))
        with st.expander("Execution funnel — chi tiết JSON", expanded=False):
            st.json(_ef)
        try:
            with SessionLocal() as _db_exo:
                from core.observability.execution_outcome_report import build_execution_outcome_report

                _exo = build_execution_outcome_report(_db_exo, window_hours=168.0)
            st.markdown("**Execution outcomes (7d, DB `trades` close + `execution_kpi_json`)**")
            _bpass = _exo.get("by_entry_timing_pass") or {}
            o1, o2, o3 = st.columns(3)
            with o1:
                st.caption("Strict closes")
                st.json(_bpass.get("strict") or {})
            with o2:
                st.caption("Soft closes")
                st.json(_bpass.get("soft") or {})
            with o3:
                st.caption("All full closes")
                st.json(_exo.get("all_full_closes") or {})
            with st.expander("Execution outcomes — full JSON", expanded=False):
                st.json(_exo)
        except Exception as _exo_err:
            st.caption(f"Execution outcome report: {_exo_err}")
    except Exception as _ef_err:
        st.caption(f"Execution funnel report: {_ef_err}")
    with st.expander("Funnel — đếm từ snapshot mới nhất", expanded=False):
        st.json(_f)
    _sslc = _tos_rep.get("strategy_shortlist_symbol_counts") or {}
    if _sslc:
        st.markdown("**Shortlist by strategy** (số symbol / strategy trong snapshot)")
        _ssc_cols = st.columns(min(4, max(1, len([k for k, v in _sslc.items() if v]))))
        _i = 0
        for strat, n in sorted(_sslc.items(), key=lambda x: (-x[1], x[0])):
            if not n:
                continue
            with _ssc_cols[_i % len(_ssc_cols)]:
                st.metric(str(strat), int(n))
            _i += 1
    _exc_top = _tos_rep.get("top_excluded_reason_codes_snapshot") or []
    if _exc_top:
        with st.expander("Top skip reasons — universe deep scan / excluded_samples (snapshot)", expanded=False):
            st.dataframe(pd.DataFrame(_exc_top), hide_index=True, width="stretch")
    st.markdown("**Scan funnel — rollup JSONL (24h / 7d)**")
    _ar = _tos_rep.get("acceptance_rollups") or {}
    _dw = _tos_rep.get("decision_log_windows") or {}
    u24, u7 = st.columns(2)
    with u24:
        st.caption("universe_acceptance_events + cycle_tick (24h)")
        st.json({"acceptance": _ar.get("24h"), "decision_log_cycles": _dw.get("24h")})
    with u7:
        st.caption("universe_acceptance_events + cycle_tick (7d)")
        st.json({"acceptance": _ar.get("7d"), "decision_log_cycles": _dw.get("7d")})
    _d24 = _dw.get("24h") or {}
    st.markdown("**Top blocking sau shortlist (24h)** — reason codes từ `rejected_symbols_sample` + `entry_rejected`")
    b1, b2 = st.columns(2)
    with b1:
        st.caption("Trong cycle_execution_summary.sample")
        st.dataframe(pd.DataFrame(_d24.get("top_reason_codes_rejected_sample") or []), hide_index=True, width="stretch")
    with b2:
        st.caption("entry_rejected events")
        st.dataframe(pd.DataFrame(_d24.get("top_reason_codes_entry_rejected") or []), hide_index=True, width="stretch")
    st.markdown("**Top symbols (24h)** — tần suất xuất hiện trong cycle summaries")
    s1, s2 = st.columns(2)
    with s1:
        st.caption("signals_fired_symbols")
        st.dataframe(pd.DataFrame(_d24.get("top_signals_fired_symbols") or []), hide_index=True, width="stretch")
    with s2:
        st.caption("opened_symbols")
        st.dataframe(pd.DataFrame(_d24.get("top_opened_symbols") or []), hide_index=True, width="stretch")
    st.markdown("**Phân loại nhanh (observability)**")
    _badges = []
    if _sc.get("scanner_universe_engine_off"):
        _badges.append("Scanner v9: **tắt** (engine off)")
    if _sc.get("no_universe_refresh_events_24h"):
        _badges.append("24h: **không** sự kiện universe_refresh")
    if _sc.get("snapshot_missing_or_unreadable"):
        _badges.append("Snapshot: **thiếu**")
    elif _sc.get("execution_symbols_empty"):
        _badges.append("**execution_symbols rỗng**")
    if _sc.get("snapshot_stale"):
        _badges.append("Snapshot **có thể cũ**")
    if _sc.get("deep_scan_zero_scored_symbols"):
        _badges.append("Deep scan: **0** scored symbols")
    elif _sc.get("zero_passing_strategy_fit_latest_snapshot"):
        _badges.append("Fit: **0** passing strategy (snapshot)")
    if _sc.get("post_shortlist_gate_pressure_24h") and not _sc.get("opened_positions_in_cycle_summaries_24h"):
        _badges.append("24h: có **reject**/signal→no-open, chưa thấy open trong summary")
    if _sc.get("opened_positions_in_cycle_summaries_24h") or _sc.get("entry_opened_events_24h"):
        _badges.append("24h: **có mở lệnh** (log)")
    if _badges:
        st.markdown(" · ".join(_badges))
    _interp = _tos_rep.get("final_interpretation") or []
    st.info("\n\n".join(f"- {x}" for x in _interp) if _interp else "Không có diễn giải tự động.")
except Exception as _tos_err:
    st.caption(f"Không build được scanner health report: {_tos_err}")
st.divider()
try:
    from core.system_v10.config import is_system_v10_enabled, load_system_v10_config

    if is_system_v10_enabled():
        st.subheader("System v10 — điều hành")
        st.caption(
            "Bật bởi `config/system_v10.v1.json` → `enabled: true`. "
            "Tài liệu: `docs/v10/system_v10_architecture.md`."
        )
        v10_cfg = load_system_v10_config()
        t_scan, t_exec, t_trad, t_port, t_learn = st.tabs(
            ["Market Scanner", "Execution Funnel", "Tradability", "Portfolio Allocation", "Learning / Advisory"]
        )
        with t_scan:
            st.markdown(
                "**Market Scanner** — Phase 2: all-strategy shortlists vs execution-scoped shortlists + diff (chỉ observability)."
            )
            try:
                import time as _time_v10s

                from core.system_v10.scan_snapshot import read_system_v10_scan_snapshot

                _v10snap = read_system_v10_scan_snapshot()
                if _v10snap:
                    _sc = _v10snap.get("scanner") or {}
                    _fr = _v10snap.get("freshness") or {}
                    _age = _fr.get("age_seconds_snapshot_vs_universe_ts")
                    _w = _v10snap.get("written_at_unix")
                    m1, m2, m3 = st.columns(3)
                    m1.metric("Snapshot version", _v10snap.get("version", "—"))
                    m2.metric("Age vs universe_ts (s)", _age if _age is not None else "—")
                    m3.metric(
                        "written_ago_s",
                        int(_time_v10s.time()) - int(_w) if _w else "—",
                    )
                    st.caption(
                        "Nguồn: `data/system_v10_scan_snapshot.json`. "
                        "`all_strategy_shortlists` = market view (4 strategy); "
                        "`execution_scoped_shortlists` = giống trên `universe_snapshot` khi single_mode."
                    )
                    st.markdown("**Shortlist by strategy (market / all-strategy)**")
                    st.json(_sc.get("all_strategy_shortlists") or _sc.get("shortlist_by_strategy") or {})
                    st.markdown("**Execution-scoped shortlists**")
                    st.json(_sc.get("execution_scoped_shortlists") or {})
                    _diff = _sc.get("symbol_set_diff") or {}
                    if _diff:
                        st.markdown("**Chênh lệch scanner ∪ vs execution ∪ vs execution_symbols**")
                        st.dataframe(
                            pd.DataFrame(
                                [
                                    {"metric": k, "value": str(v)[:500] if not isinstance(v, list) else v[:30]}
                                    for k, v in _diff.items()
                                ]
                            ),
                            hide_index=True,
                            width="stretch",
                        )
                    _rank = _sc.get("ranked_opportunities") or {}
                    if _rank:
                        st.markdown("**Phase 3 — opportunity ranking**")
                        _apply_r = bool((v10_cfg.get("execution") or {}).get("apply_opportunity_ranking"))
                        st.caption(
                            "`phase3_opportunity_ranking.enabled`. "
                            + (
                                "**Intervention:** `execution.apply_opportunity_ranking=true` — `execution_symbols` được thu hẹp theo `execution_scope_top` khi refresh universe."
                                if _apply_r
                                else "**Observe:** `execution.apply_opportunity_ranking=false` — ranking chỉ trên snapshot; không đổi `execution_symbols`."
                            )
                        )
                        ra = _rank.get("all_strategy_top") or []
                        rm = _rank.get("missed_due_to_execution_scope") or []
                        r1, r2 = st.columns(2)
                        r1.metric("Top all-strategy (rows)", len(ra))
                        r2.metric("Missed (mạnh, ngoài execution_symbols)", len(rm))
                        if ra:
                            st.markdown("**Top ranked — all-strategy market view**")
                            st.dataframe(pd.DataFrame(ra), hide_index=True, width="stretch")
                        if rm:
                            st.markdown("**Ứng viên bị bỏ lỡ do execution scope**")
                            st.dataframe(pd.DataFrame(rm), hide_index=True, width="stretch")
                    _p35 = v10_cfg.get("phase35_ranking_validation") or {}
                    if bool(_p35.get("enabled")):
                        st.divider()
                        st.markdown("**Phase 3.5 — Ranking validation** (snapshot vs `decision_log`, read-only)")
                        st.caption(
                            "Bật `phase35_ranking_validation.enabled` trong `config/system_v10.v1.json`. "
                            "Chi tiết: `docs/v10/system_v10_phase35_ranking_validation.md`."
                        )
                        if _rank:
                            try:
                                from core.system_v10.ranking_validation import build_ranking_validation_report

                                _wh_raw = _p35.get("windows_hours") or [24, 168]
                                _wh = tuple(
                                    int(x)
                                    for x in _wh_raw
                                    if str(x).strip().lstrip("-").isdigit() and int(x) > 0
                                )
                                if not _wh:
                                    _wh = (24, 168)
                                _p35rep = build_ranking_validation_report(
                                    snapshot=_v10snap,
                                    windows_hours=_wh,
                                    top_reject_n=int(_p35.get("top_reject_codes_n") or 12),
                                    top_blocked_n=int(_p35.get("top_blocked_list_n") or 15),
                                )
                                if _p35rep.get("ok"):
                                    for _wlbl, _wdata in (_p35rep.get("windows") or {}).items():
                                        st.markdown(f"**Cửa sổ {_wlbl}** — theo nhóm ranked")
                                        st.dataframe(
                                            pd.DataFrame(
                                                [
                                                    {"group": gk, **(gv if isinstance(gv, dict) else {})}
                                                    for gk, gv in _wdata.items()
                                                ]
                                            ),
                                            hide_index=True,
                                            width="stretch",
                                        )
                                    st.markdown("**Top-ranked but blocked** (execution_scope_top: có reject, không open)")
                                    _tb = _p35rep.get("top_ranked_but_blocked") or {}
                                    for _wlbl, _rows in _tb.items():
                                        st.caption(_wlbl)
                                        st.dataframe(
                                            pd.DataFrame(_rows) if _rows else pd.DataFrame(),
                                            hide_index=True,
                                            width="stretch",
                                        )
                                    st.markdown("**Missed due to scope** (ứng viên mạnh ngoài execution_symbols)")
                                    _ms = _p35rep.get("missed_due_to_scope") or {}
                                    for _wlbl, _pack in _ms.items():
                                        st.caption(_wlbl)
                                        _gm = _pack.get("group_metrics") if isinstance(_pack, dict) else None
                                        if isinstance(_gm, dict):
                                            st.json(_gm)
                                        _sr = _pack.get("sample_rows") if isinstance(_pack, dict) else []
                                        st.dataframe(
                                            pd.DataFrame(_sr) if _sr else pd.DataFrame(),
                                            hide_index=True,
                                            width="stretch",
                                        )
                                    with st.expander("Phase 3.5 — raw report JSON", expanded=False):
                                        st.json(_p35rep)
                                else:
                                    st.info(_p35rep.get("error") or "Không build được ranking validation.")
                            except Exception as _p35e:
                                st.caption(str(_p35e))
                        else:
                            st.caption("Chưa có `ranked_opportunities` trên snapshot — bật phase3 opportunity ranking.")
                    _p4a = v10_cfg.get("phase4a_advisory_router") or {}
                    if bool(_p4a.get("enabled")):
                        st.divider()
                        st.markdown("**Phase 4a — Advisory router** (chỉ ghi log + file; không đổi routing)")
                        st.caption(
                            "`phase4a_advisory_router.enabled` — `docs/v10/system_v10_phase4a_advisory_router.md`."
                        )
                        try:
                            from core.system_v10.advisory_router import read_last_advisory_decision

                            _adv = read_last_advisory_decision()
                            if _adv:
                                st.markdown("**Advisory best candidate (lần emit gần nhất)**")
                                st.json(_adv.get("advisory_best_candidate") or {})
                                st.markdown("**Why not chosen — các top peer còn lại**")
                                st.dataframe(
                                    pd.DataFrame(_adv.get("why_not_chosen_for_top_peers") or []),
                                    hide_index=True,
                                    width="stretch",
                                )
                                st.markdown("**Execution reality vs advisory choice**")
                                st.json(_adv.get("execution_reality_vs_advisory") or {})
                                st.markdown(
                                    "**Missed due to execution scope** (khi fallback all-strategy hoặc missed score cao hơn chosen)"
                                )
                                st.json(_adv.get("missed_due_to_execution_scope_context") or {})
                                with st.expander("Phase 4a — excerpt ranking_validation + meta", expanded=False):
                                    st.json(
                                        {
                                            "emitted_at_unix": _adv.get("emitted_at_unix"),
                                            "snapshot_written_at_unix": _adv.get("snapshot_written_at_unix"),
                                            "ranking_validation_excerpt": _adv.get("ranking_validation_excerpt"),
                                        }
                                    )
                                with st.expander("Phase 4a — full advisory payload", expanded=False):
                                    st.json(_adv)
                            else:
                                st.info(
                                    "Chưa có file advisory last — cần cycle chạy xong với snapshot có `ranked_opportunities`."
                                )
                        except Exception as _p4e:
                            st.caption(str(_p4e))
                    _p4b = v10_cfg.get("phase4b_advisory_outcome_comparison") or {}
                    if bool(_p4b.get("enabled")):
                        st.divider()
                        st.markdown("**Phase 4b — Advisory vs execution outcomes** (proxy return từ klines)")
                        st.caption(
                            "`phase4b_advisory_outcome_comparison.enabled` — "
                            "`docs/v10/system_v10_phase4b_advisory_outcome_comparison.md`."
                        )
                        try:
                            from core.system_v10.advisory_outcome_comparison import (
                                build_advisory_outcome_comparison_report,
                            )

                            _p4brep = build_advisory_outcome_comparison_report()
                            if _p4brep.get("ok"):
                                st.markdown("**Tổng hợp theo horizon**")
                                st.json(_p4brep.get("overall") or {})
                                st.markdown("**Breakdown — strategy / regime / scope fallback**")
                                st.json(
                                    {
                                        "by_advisory_strategy": _p4brep.get(
                                            "breakdown_by_advisory_strategy"
                                        ),
                                        "by_regime": _p4brep.get("breakdown_by_regime"),
                                        "by_scope_fallback": _p4brep.get(
                                            "breakdown_by_scope_fallback"
                                        ),
                                    }
                                )
                                st.markdown(
                                    "**Missed due to execution scope — outperform advisory (proxy)**"
                                )
                                st.dataframe(
                                    pd.DataFrame(
                                        _p4brep.get("missed_due_to_scope_outperformed") or []
                                    ),
                                    hide_index=True,
                                    width="stretch",
                                )
                                st.caption(
                                    f"Tổng trường hợp outperform: "
                                    f'{_p4brep.get("missed_due_to_scope_outperformed_total_n")}'
                                )
                                with st.expander("Phase 4b — raw report", expanded=False):
                                    st.json(_p4brep)
                        except Exception as _p4be:
                            st.caption(str(_p4be))
                    with st.expander("Full scan snapshot JSON", expanded=False):
                        st.json(_v10snap)
                else:
                    st.info("Chưa có scan snapshot — chờ universe refresh hoặc kiểm tra path trong config.")
                from core.universe.service import read_universe_snapshot

                _sn = read_universe_snapshot()
                if _sn:
                    with st.expander("So sánh: universe_snapshot.json (cùng nguồn refresh)", expanded=False):
                        st.json(
                            {
                                "universe_summary": _sn.get("universe_summary"),
                                "strategy_shortlists": _sn.get("strategy_shortlists"),
                                "execution_symbols_n": len(_sn.get("execution_symbols") or []),
                            }
                        )
            except Exception as _e:
                st.caption(str(_e))
        with t_exec:
            st.markdown("**Execution Funnel** — funnel snapshot + rollup `entry_rejected` theo v10 gate group (24h).")
            try:
                import time as _time_v10b

                from core.observability.token_opportunity_scanner_health import build_token_opportunity_scanner_health_report
                from core.system_v10.decision_tail_v10 import rollup_entry_rejects_v10

                _r10 = build_token_opportunity_scanner_health_report()
                _since = _time_v10b.time() - 24 * 3600.0
                _rollup = rollup_entry_rejects_v10(since_ts=_since)
                _snap_f = None
                try:
                    from core.system_v10.scan_snapshot import read_system_v10_scan_snapshot

                    _snap_f = read_system_v10_scan_snapshot()
                except Exception:
                    pass
                _rk = ((_snap_f or {}).get("scanner") or {}).get("ranked_opportunities") or {}
                _ex_top = _rk.get("execution_scope_top") or []
                st.markdown("**Phase 3 — top ranked trong execution scope** (từ cùng snapshot)")
                if _ex_top:
                    st.dataframe(pd.DataFrame(_ex_top), hide_index=True, width="stretch")
                else:
                    st.caption("Không có block ranking (tắt phase3) hoặc không có ứng viên pass trong execution_symbols.")
                st.caption(
                    "Đối chiếu funnel cycle: `sum_raw_candidates` / `sum_signals_fired` / `sum_opened` trong object dưới."
                )
                st.json(
                    {
                        "funnel_from_snapshot": _r10.get("funnel_from_snapshot"),
                        "decision_log_windows_24h": (_r10.get("decision_log_windows") or {}).get("24h"),
                        "entry_rejected_v10_rollup_24h": _rollup,
                        "scenario_flags": _r10.get("scenario_flags"),
                    }
                )
            except Exception as _e2:
                st.caption(str(_e2))
        with t_trad:
            st.markdown("**Tradability** — floor từ profit config + đếm reject gắn tag `tradability` (24h, decision_log).")
            try:
                import time as _time_v10c

                from core.profit.profit_config_resolve import load_profit_config_resolved
                from core.system_v10.decision_tail_v10 import rollup_entry_rejects_v10

                _pc = load_profit_config_resolved()
                _since2 = _time_v10c.time() - 24 * 3600.0
                _roll2 = rollup_entry_rejects_v10(since_ts=_since2)
                st.json(
                    {
                        "profit_sizing_floor": {
                            "internal_min_trade_usd": (_pc.get("sizing") or {}).get("internal_min_trade_usd"),
                            "mr_only_min_trade_usd": (_pc.get("sizing") or {}).get("mr_only_min_trade_usd"),
                            "tradable_floor_clamp_when_viable": (_pc.get("sizing") or {}).get(
                                "tradable_floor_clamp_when_viable"
                            ),
                            "pre_brain_tradability_guard": (_pc.get("sizing") or {}).get("pre_brain_tradability_guard"),
                        },
                        "decision_log_tradability_rollup_24h": {
                            "tradability_floor_tag_count": _roll2.get("tradability_floor_tag_count"),
                            "v10_gate_group_counts": _roll2.get("v10_gate_group_counts"),
                            "entry_rejected_matched_n": _roll2.get("entry_rejected_matched_n"),
                        },
                    }
                )
            except Exception as _e3:
                st.caption(str(_e3))
        with t_port:
            st.markdown("**Portfolio** — core vs exploration (Phase 4). Hiện: exploration quota config.")
            try:
                from core.observability.anti_freeze_metrics import load_anti_freeze_config

                _af = load_anti_freeze_config()
                st.json({"exploration_quota": _af.get("exploration_quota"), "v10_portfolio": v10_cfg.get("portfolio_allocation")})
            except Exception as _e4:
                st.caption(str(_e4))
        with t_learn:
            st.markdown("**Learning / Advisory** — tuning chỉ đề xuất; không auto-apply mặc định.")
            st.json(v10_cfg.get("learning") or {})
            st.caption("CLI: `scripts/report_gate_tuning_*.py` — xem `docs/v9/gate_tuning_phase_3_engine.md`.")
        with st.expander("Raw `system_v10` config", expanded=False):
            st.json(v10_cfg)
except Exception:
    pass
_runtime_single_strategy = (get_effective_single_strategy_mode() or "").strip()
quotes_now = {}
signals_now = []  # Ứng viên strategy (mỗi dòng = 1 strategy fire; giống bước evaluate đầu của Worker)
system_insights = []  # Mô tả "hệ thống đang nghĩ gì" cho từng symbol
try:
    quotes_now = get_quotes_with_fallback(active_watchlist)
    _price_src = (getattr(settings, "price_source", "cmc") or "cmc").strip().lower()
    _src_label = "Binance (Spot + Futures)" if _price_src == "binance" else "CoinMarketCap"
    st.sidebar.caption(f"Nguồn giá: **{_src_label}**. Muốn SIREN từ Binance Futures → đặt PRICE_SOURCE=binance trong .env")
    strategies = build_strategy_set()
    if _runtime_single_strategy:
        strategies = [s for s in strategies if getattr(s, "name", "") == _runtime_single_strategy]
    _cand_cfg = load_candidate_quality_config()
    _min_r = float(_cand_cfg.get("min_candidate_r_multiple", 0.8) or 0.8)
    _profit_cfg = load_profit_config_resolved()
    _sw_cfg = (_profit_cfg.get("strategy_weight") or {})
    try:
        with SessionLocal() as _wdb:
            _strategy_weights = compute_strategy_weights(
                _wdb,
                portfolio_id=(portfolios[0].id if portfolios else None),
                lookback_days=int(_sw_cfg.get("lookback_days", 30)),
                min_sample=int(_sw_cfg.get("min_sample", 5)),
                weight_min=float(_sw_cfg.get("weight_min", 0.25)),
                weight_max=float(_sw_cfg.get("weight_max", 1.5)),
            )
    except Exception:
        _strategy_weights = {}
    for symbol, q in quotes_now.items():
        chg, vol = q.percent_change_24h, q.volume_24h
        regime = derive_regime(chg, vol)
        # Tại sao regime này
        if chg > 5 and vol > 5_000_000:
            regime_reason = f"change_24h={chg:.1f}% > 5 và volume={vol/1e6:.1f}M > 5M → high_momentum"
        elif chg < -5:
            regime_reason = f"change_24h={chg:.1f}% < -5 → risk_off"
        else:
            regime_reason = f"change_24h={chg:.1f}%, volume={vol/1e6:.1f}M → balanced (không đủ điều kiện high_momentum/risk_off)"
        strategy_reasons = []
        first_signal_for_symbol = None
        klines_1h_full: list = []
        try:
            klines_1h_full = list(get_klines_1h(symbol, 25) or [])
        except Exception:
            klines_1h_full = []
        klb = len(klines_1h_full)
        klines_for_eval = klines_1h_full if klb else None
        for strat in strategies:
            sig = strat.evaluate(symbol, q.price, chg, vol, regime, klines_1h=klines_for_eval)
            if sig:
                strategy_reasons.append(f"**{strat.name}**: CÓ ỨNG VIÊN (strategy) — {sig.rationale}")
                if first_signal_for_symbol is None:
                    first_signal_for_symbol = sig
                _pr = planned_r_multiple(sig)
                _vol_diag = check_volatility_guard(symbol, q, klines_1h_full, config=_profit_cfg)
                _conf_mult = get_confidence_multiplier(
                    float(sig.confidence or 0),
                    _profit_cfg,
                    strategy_name=getattr(sig, "strategy_name", None),
                )
                _reg_mult = get_regime_score(regime, _profit_cfg, strategy_name=getattr(sig, "strategy_name", None))
                _sw = get_strategy_weight(_strategy_weights, sig.strategy_name)
                _single_mode = _runtime_single_strategy
                _single_block = bool(_single_mode and sig.strategy_name != _single_mode)
                _blocked_policy = bool(
                    (_conf_mult <= 0.75 and float(sig.confidence or 0) < 0.6)
                    or (_reg_mult <= 0.5)
                    or (_sw <= 0.6)
                    or _single_block
                )
                _blocked_exchange_min = bool(
                    sig.entry_price
                    and abs(float(sig.entry_price) - float(sig.stop_loss or sig.entry_price)) > 0
                    and (
                        30.0
                        * 0.01
                        / max(abs(float(sig.entry_price) - float(sig.stop_loss or sig.entry_price)), 1e-9)
                        * float(sig.entry_price)
                        < 25.0
                    )
                )
                _exec_ok = (_pr is not None and _pr >= _min_r) and not _blocked_policy and not _blocked_exchange_min
                _eq_preview = float(getattr(settings, "default_capital_usd", 1000) or 1000)
                try:
                    _gr = dashboard_candidate_guardrail_row(
                        sig=sig,
                        regime=regime,
                        klines_1h=klines_1h_full,
                        guard_cfg=(_profit_cfg.get("entry_guardrails") or {}),
                        equity_usd=_eq_preview,
                    )
                except Exception:
                    _gr = {}
                signals_now.append({
                    "symbol": symbol,
                    "regime": regime,
                    "strategy": sig.strategy_name,
                    "side": sig.side,
                    "entry": sig.entry_price,
                    "entry_price": sig.entry_price,
                    "stop_loss": sig.stop_loss,
                    "take_profit": sig.take_profit,
                    "rationale": sig.rationale[:80] + "..." if len(sig.rationale) > 80 else sig.rationale,
                    "confidence": sig.confidence,
                    "planned_r_multiple": round(float(_pr), 4) if _pr is not None else None,
                    "min_candidate_r_multiple": _min_r,
                    "executable_after_sizing": _exec_ok,
                    "blocked_by_policy": _blocked_policy,
                    "blocked_by_volatility": bool(
                        (not _vol_diag.allow_trade)
                        or _vol_diag.reduce_size_pct >= 0.5
                    ),
                    "volatility_allow_trade": bool(_vol_diag.allow_trade),
                    "volatility_reduce_size_pct": float(_vol_diag.reduce_size_pct),
                    "volatility_reason": _vol_diag.block_reason,
                    "confidence_multiplier": round(float(_conf_mult), 4),
                    "regime_multiplier": round(float(_reg_mult), 4),
                    "strategy_weight": round(float(_sw), 4),
                    "single_strategy_block": _single_block,
                    "blocked_by_exchange_min": _blocked_exchange_min,
                    "pipeline_stage": "strategy_candidate",
                    "klines_1h_bars": klb,
                    "levels_from_structure": bool(getattr(sig, "levels_from_structure", False)),
                    "stop_distance_pct": _gr.get("stop_distance_pct_after_floor") or _gr.get("stop_distance_pct"),
                    "final_notional_pct_of_equity": _gr.get("final_notional_pct_preview"),
                    "risk_efficiency_ratio": _gr.get("risk_efficiency_ratio_preview"),
                    "stop_floor_applied": _gr.get("stop_floor_applied"),
                    "notional_cap_applied": _gr.get("notional_cap_would_apply") or "no",
                    "mr_reversal_confirmation": _gr.get("mr_reversal_confirmation"),
                    "rejection_stage": _gr.get("rejection_stage"),
                })
            else:
                if strat.name == "trend_following":
                    r = "CÓ" if (regime == "high_momentum" and chg > 3) else f"KHÔNG (regime={regime}, change_24h={chg:.1f})"
                elif strat.name == "breakout_momentum":
                    r = "CÓ" if (chg > 6 and vol > 10_000_000) else f"KHÔNG (change_24h={chg:.1f}, volume={vol/1e6:.0f}M)"
                elif strat.name == "mean_reversion":
                    r = "CÓ" if chg < -6 else f"KHÔNG (change_24h={chg:.1f} > -6)"
                elif strat.name == "liquidity_sweep_reversal":
                    r = "CÓ" if (4 <= chg <= 10 and regime == "high_momentum") else f"KHÔNG (change_24h={chg:.1f}, regime={regime})"
                else:
                    r = "KHÔNG"
                strategy_reasons.append(f"**{strat.name}**: {r}")
        # Trạng thái đường giá (nến 1h nếu có)
        price_state = "tăng mạnh" if chg > 3 else ("giảm mạnh" if chg < -3 else "sideway")
        candle_state = ""
        trend_development = ""
        try:
            klines = get_klines_1h(symbol, 2)
            if klines:
                last = klines[-1]
                o = getattr(last, "open", None)
                c = getattr(last, "close", None)
                if o and c:
                    body_pct = abs(c - o) / o * 100 if o else 0
                    candle_state = f"Nến 1h: {'xanh (tăng)' if c >= o else 'đỏ (giảm)'}, body {body_pct:.1f}%"
                if regime == "high_momentum":
                    trend_development = "Xu hướng tăng mạnh; tỷ lệ tiếp tục cao nếu volume giữ. Rủi ro: đuổi đỉnh."
                elif regime == "risk_off":
                    trend_development = "Xu hướng giảm; có thể bounce (mean reversion) hoặc giảm tiếp. Theo dõi volume."
                else:
                    trend_development = "Cân bằng; chờ breakout (momentum) hoặc vùng oversold (mean reversion)."
        except Exception:
            if regime == "high_momentum":
                trend_development = "Xu hướng tăng mạnh; tỷ lệ tiếp tục cao nếu volume giữ."
            elif regime == "risk_off":
                trend_development = "Xu hướng giảm; có thể bounce hoặc giảm tiếp."
            else:
                trend_development = "Cân bằng; chờ breakout hoặc mean reversion."
        # Dấu hiệu tiếp theo (chỉ = ứng viên strategy — Worker còn context gates + risk + scale-in)
        if first_signal_for_symbol:
            sig = first_signal_for_symbol
            zone = sig.entry_price * 0.005
            entry_signals = (
                f"**Ứng viên** {sig.side.upper()} (chưa qua pipeline Worker): vùng {sig.entry_price - zone:.4f}–{sig.entry_price + zone:.4f} "
                f"({sig.strategy_name}). SL={sig.stop_loss:.4f}, TP={sig.take_profit:.4f}. "
                f"Nến 1h dùng evaluate: **{klb}** bar. {sig.rationale[:55]}..."
            )
        else:
            first_no = next((r for r in strategy_reasons if "KHÔNG" in r), "")
            entry_signals = "Chưa đủ điều kiện. " + (first_no.replace("**", "").replace("**:", ": ") if first_no else "Chờ regime/giá phù hợp.")
        system_insights.append({
            "symbol": symbol,
            "price": q.price,
            "change_24h": chg,
            "volume_24h": vol,
            "regime": regime,
            "regime_reason": regime_reason,
            "strategy_reasons": strategy_reasons,
            "price_state": price_state,
            "candle_state": candle_state,
            "trend_development": trend_development,
            "entry_signals": entry_signals,
        })
except Exception as e:
    st.sidebar.warning(f"Không lấy được giá: {e}")

# Symbol trong watchlist nhưng không có giá (vd. SIREN không có cặp trên Binance → cần CMC key để fallback)
if active_watchlist:
    _missing = [s for s in active_watchlist if s and s not in quotes_now]
    if _missing and quotes_now:
        st.sidebar.caption(f"Chưa có giá: {', '.join(_missing)}. Nếu dùng Binance, thử thêm CMC_API_KEY trong .env để lấy từ CMC.")

with SessionLocal() as db:
    # Kiểm tra SL/TP ngay khi mở/refresh dashboard để đóng lệnh đã chạm SL/TP (không cần chờ Worker)
    try:
        closed = SimulationCycle().check_sl_tp_and_close(db, "Paper Portfolio")
        if closed.get("closed", 0) > 0:
            db.commit()
    except Exception:
        db.rollback()

    portfolios = list(db.scalars(select(Portfolio)))
    positions = list(db.scalars(select(Position)))
    trades = list(db.scalars(select(Trade)))
    journals = list(db.scalars(select(JournalEntry)))
    reports = list(db.scalars(select(DailyReport).order_by(DailyReport.report_date.desc())))
    snapshots = list(db.scalars(select(DailySnapshot).order_by(DailySnapshot.snapshot_date.desc())))

    total_cash = sum(p.cash_usd for p in portfolios)
    realized_pnl = round(sum(t.pnl_usd for t in trades if t.action == "close"), 2)
    open_positions = [p for p in positions if p.is_open]
    open_count = len(open_positions)

    # Luôn lấy giá cho symbol của lệnh đang mở (để hiển thị lời/lỗ và cho phép đóng lệnh)
    position_symbols = list({p.symbol for p in open_positions if p.symbol})
    missing_for_quotes = [s for s in position_symbols if s not in quotes_now]
    if missing_for_quotes:
        try:
            extra_quotes = get_quotes_with_fallback(missing_for_quotes)
            quotes_now = {**quotes_now, **extra_quotes}
        except Exception:
            pass

    # Unrealized PnL (current price from CMC)
    unrealized_pnl = 0.0
    equity_estimate = total_cash
    for p in open_positions:
        if p.symbol in quotes_now:
            price_now = quotes_now[p.symbol].price
            direction = 1 if p.side == "long" else -1
            unrealized_pnl += (price_now - p.entry_price) * p.quantity * direction
            if p.side == "long":
                equity_estimate += price_now * p.quantity
            else:
                equity_estimate += (p.entry_price - price_now) * p.quantity

    # ---- Row 1: Cash, Lời/lỗ, Positions, Equity ----
    _binance_info = None
    try:
        _exec = get_execution_backend()
        if hasattr(_exec, "get_balance_info"):
            _binance_info = _exec.get_balance_info()
    except Exception:
        pass

    # Khi có Binance: dùng lời/lỗ chưa chốt từ sàn (khớp số dư thực tế); không có thì dùng unrealized_pnl từ DB/giá
    unrealized_display = unrealized_pnl
    if _binance_info is not None and "cross_un_pnl" in _binance_info:
        unrealized_display = _binance_info["cross_un_pnl"]

    total_pnl = realized_pnl + unrealized_display  # Tổng lời/lỗ = đã chốt + chưa chốt → biết đang lời hay lỗ

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Cash (USD)", f"{total_cash:,.2f}")
    c2.metric("Lời/lỗ đã chốt (USD)", f"{realized_pnl:,.2f}")
    c3.metric("Lời/lỗ chưa chốt (USD)", f"{unrealized_display:,.2f}")
    c4.metric("Số lệnh đang mở", open_count)
    c5.metric("Tổng equity (ước tính, USD)", f"{equity_estimate:,.2f}")

    if _binance_info is not None:
        avail = _binance_info.get("available_balance")
        total_eq = _binance_info.get("total_equity")
        st.markdown("**Số dư thực tế trên Binance**")
        b1, b2, b3 = st.columns(3)
        b1.metric("Khả dụng (có thể mở lệnh)", f"{avail:,.2f}" if avail is not None else "—", "USDT")
        b2.metric("Tổng equity (ví + lời/lỗ chưa chốt)", f"{total_eq:,.2f}" if total_eq is not None else "—", "USDT")
        total_pnl_str = f"{total_pnl:+,.2f} USD"
        b3.metric("Tổng lời/lỗ (đã chốt + chưa chốt)", total_pnl_str, "Đang lời" if total_pnl >= 0 else "Đang lỗ")
        st.caption(
            "**Cách tính:** Số dư lấy trực tiếp từ Binance (Khả dụng = tiền có thể vào lệnh mới; Tổng equity = wallet + lời/lỗ chưa chốt trên sàn). "
            "**Lời/lỗ đã chốt** = tổng PnL các lệnh đã đóng (DB). **Lời/lỗ chưa chốt** = từ Binance (crossUnPnl). "
            "**Đang lời hay lỗ** = **Tổng lời/lỗ** = đã chốt + chưa chốt: **dương = lời**, **âm = lỗ**. Cash bên trên là DB (Worker cập nhật = available Binance khi chạy)."
        )
    else:
        st.markdown("**Tổng lời/lỗ (đã chốt + chưa chốt)**")
        st.metric("Kết quả", f"{total_pnl:+,.2f} USD", "Đang lời" if total_pnl >= 0 else "Đang lỗ")
        st.caption(
            "**Cash** = số tiền có thể cược (giảm khi mở lệnh, tăng khi đóng). "
            "**Lời/lỗ đã chốt** = tổng PnL các lệnh đã đóng. **Lời/lỗ chưa chốt** = theo giá hiện tại. "
            "**Đang lời hay lỗ** = **Tổng lời/lỗ** = đã chốt + chưa chốt: **dương = lời**, **âm = lỗ**. "
            "Tổng equity = Cash + giá trị vị thế đang mở. Nếu Cash âm, dùng **Đồng bộ từ Binance** hoặc **Reset Cash** trong Thao tác thủ công."
        )

    # ---- Sự thông minh của hệ thống ----
    st.subheader("Sự thông minh của hệ thống")
    st.caption(
        "Regime + **ứng viên strategy** (evaluate + klines 1h). "
        "Mục **Luồng quyết định** bên dưới đối chiếu với Worker (blocked + decision_log). "
        "AI tình huống: Worker mỗi 15 phút cho symbol có vị thế."
    )
    for ins in system_insights:
        with st.expander(f"**{ins['symbol']}** — giá {ins['price']:.4f} | 24h {ins['change_24h']:+.1f}% | {ins['regime']} | {ins.get('price_state', '')}", expanded=False):
            st.markdown("**Trạng thái hiện tại**")
            st.markdown(f"- Regime: **{ins['regime']}** — {ins['regime_reason']}")
            st.markdown(f"- Đường giá 24h: **{ins.get('price_state', '—')}** (volume 24h: {ins.get('volume_24h', 0)/1e6:.1f}M)")
            if ins.get("candle_state"):
                st.markdown(f"- Nến 1h: {ins['candle_state']}")
            st.markdown("**Xu hướng & tỷ lệ phát triển hình thái**")
            st.markdown(ins.get("trend_development", "—"))
            st.markdown("**Ứng viên (chưa qua risk/gates Worker)**")
            st.markdown(ins.get("entry_signals", "—"))
            st.markdown("**Từng chiến lược:**")
            for line in ins["strategy_reasons"]:
                st.markdown("- " + line)
    wl_set = {s.strip().upper() for s in active_watchlist if s.strip()}
    blocked_watchlist = []
    try:
        from core.rejected_signals_log import get_rejected_signals

        for row in get_rejected_signals(limit=80):
            sym = (row.get("symbol") or "").strip().upper()
            if sym and sym in wl_set:
                blocked_watchlist.append(row)
    except Exception:
        pass
    recent_worker = []
    try:
        recent_worker = tail_decision_log_entries(
            limit=80,
            symbols=wl_set if wl_set else None,
            events={"entry_rejected", "entry_opened", "cycle_execution_summary", "anti_freeze_watchdog"},
            always_include_events={"cycle_execution_summary", "anti_freeze_watchdog"},
        )
    except Exception:
        recent_worker = []
    recent_cycle_summaries = [r for r in recent_worker if r.get("event") == "cycle_execution_summary"]
    recent_entry_events = [r for r in recent_worker if r.get("event") in ("entry_rejected", "entry_opened")]

    st.subheader("Luồng quyết định: Dashboard vs Worker")
    st.caption(
        "**Dashboard** = bước `strategy.evaluate` + cùng nguồn klines 1h (25 bar) như Worker — **chưa** gồm combo, entry context gates, entry timing, volatility guard, risk sizing, scale-in. "
        "**Worker** mới quyết định mở lệnh thật. Số dòng ứng viên ở đây **không** bằng số lệnh có thể vào."
    )
    c_a, c_b, c_c = st.columns(3)
    _scope_lbl = _runtime_single_strategy or "(tất cả strategy)"
    with c_a:
        st.metric(
            "Ứng viên (Dashboard, scope runtime)",
            len(signals_now),
            help=f"Chỉ strategy trong scope Worker hiện tại: **{_scope_lbl}**. Mỗi dòng = 1 (symbol, strategy) fire.",
        )
    with c_b:
        st.metric(
            "Worker: entry_rejected (effective watchlist)",
            sum(1 for r in recent_entry_events if r.get("event") == "entry_rejected"),
            help="Lọc theo **active/effective watchlist** (manual + MR shortlist khi bật).",
        )
    with c_c:
        st.metric(
            "Worker: entry_opened (effective watchlist)",
            sum(1 for r in recent_entry_events if r.get("event") == "entry_opened"),
            help="Lọc theo **active/effective watchlist** (manual + MR shortlist khi bật).",
        )
    if blocked_watchlist:
        with st.expander("Tín hiệu bị Worker từ chối (blocked_signals.json, watchlist)", expanded=False):
            st.caption("Gồm risk reject (vd. volatility_guard) và **scale-in từ chối** (`SCALE_IN_REJECTED`) từ Worker.")
            st.dataframe(pd.DataFrame(blocked_watchlist), width="stretch")
    else:
        st.caption("Chưa có mục blocked_signals.json cho symbol watchlist (hoặc file trống).")
    if recent_cycle_summaries:
        with st.expander("Worker: cycle_execution_summary (mỗi cycle — universe + MR shortlist + ứng viên)", expanded=True):
            st.caption(
                "Một dòng mỗi lần Worker chạy cycle: `effective_execution_symbols`, `evaluated_candidate_symbols`, "
                "`signals_fired_symbols`, `opened_symbols`, v.v. Không phụ thuộc symbol filter watchlist."
            )
            for r in recent_cycle_summaries[-8:]:
                st.json(r.get("payload") or {})
    _af_snap = None
    for _r in reversed(recent_cycle_summaries or []):
        _pl = _r.get("payload") if isinstance(_r.get("payload"), dict) else {}
        if isinstance(_pl.get("anti_freeze"), dict):
            _be_af = _pl.get("bot_edge") if isinstance(_pl.get("bot_edge"), dict) else {}
            _af_snap = {
                "ts": _r.get("ts"),
                **(_pl.get("anti_freeze") or {}),
                "execution_band": _be_af.get("execution_band"),
                "anti_freeze_shadow_only": _be_af.get("anti_freeze_shadow_only"),
            }
            break
    if _af_snap:
        with st.expander("Anti-freeze metrics (chu kỳ Worker gần nhất)", expanded=False):
            st.caption(
                "`raw_candidates_count` / soft vs hard blocked từ `rejected_signals` trong cycle; "
                "`freeze_hint_high_raw_high_hard` = nghi policy đang chặn quá tay. `edge_slope` bật trong `config/anti_freeze.v1.json`."
            )
            st.json(_af_snap)
    try:
        from core.observability.anti_freeze_metrics import stale_candidate_freeze_warning

        _freeze_4h = stale_candidate_freeze_warning(recent_cycle_summaries or [], hours=4.0)
    except Exception:
        _freeze_4h = {}
    if _freeze_4h.get("active"):
        st.warning(
            "**Anti-freeze (4h):** có `raw_candidates_count` > 0 trong cửa sổ nhưng mọi `cycle_execution_summary` "
            f"gần đây đều `signals_fired_count` = 0 (N={_freeze_4h.get('cycles_in_window')}). "
            "Xem watchdog / gate soft-fail trong `config/anti_freeze.v1.json`."
        )
    _wdog = [x for x in recent_worker if x.get("event") == "anti_freeze_watchdog"]
    if _wdog:
        with st.expander("Anti-freeze watchdog (TTL relax min score)", expanded=False):
            st.json(_wdog[-1].get("payload") or {})
    st.subheader("Vận hành essential — Gate tuning v1")
    st.caption(
        "`docs/v9/auto_gate_tuning_and_essential_dashboard.md` + Phase 2 scoring (`docs/v9/gate_tuning_phase_2_scoring.md`): flow, gates, proposals, tier, guardrails. "
        "Đề xuất tuning: `python scripts/report_gate_tuning_candidates.py`."
    )
    try:
        import json as _json_ess

        from core.observability.anti_freeze_metrics import load_anti_freeze_config
        from core.observability.gate_tuning_engine import compute_ranking_bundle, recent_proposals_from_store
        from core.observability.gate_tuning_policy import load_gate_tuning_policy
        from core.observability.penalty_engine import load_penalty_engine_config
        from core.observability.tier_outcome_metrics import tier_outcome_summary

        _gt_pol = load_gate_tuning_policy()
        _gt_bundle = compute_ranking_bundle(hours_primary=24.0, hours_compare=168.0)
        _gt_impact = _gt_bundle["impact_24"]
        _gt_rank = _gt_bundle["ranking"]
        _gt_flow = _gt_impact.get("latest_flow") or {}
        _gt_af_root = load_anti_freeze_config()
        _gt_pe = load_penalty_engine_config(_gt_af_root)
        _gt_gates_cfg = _gt_pe.get("gates") if isinstance(_gt_pe.get("gates"), dict) else {}

        st.markdown("**1) Bot flow health** (decision_log 24h + summary mới nhất)")
        g1, g2, g3, g4, g5, g6 = st.columns(6)
        g1.metric("Raw candidates (last summary)", _gt_flow.get("raw_candidates_count") if _gt_flow.get("raw_candidates_count") is not None else "—")
        g2.metric("Signals fired", _gt_flow.get("signals_fired_count") if _gt_flow.get("signals_fired_count") is not None else "—")
        g3.metric("Opened", _gt_flow.get("opened_count") if _gt_flow.get("opened_count") is not None else "—")
        g4.metric("Soft blocked (last summary)", _gt_flow.get("soft_blocked_count") if _gt_flow.get("soft_blocked_count") is not None else "—")
        g5.metric("Hard blocked (last summary)", _gt_flow.get("hard_blocked_count") if _gt_flow.get("hard_blocked_count") is not None else "—")
        _stale_lbl = "ON" if _gt_impact.get("stale_candidate_warning_4h_active") else "off"
        g6.metric("Stale candidate (4h)", _stale_lbl)

        st.markdown("**2) Top blocking gates** (Phase 2: missed/protective từ `shadow_outcome` khi có follow-up)")
        _top5 = _gt_rank[:5]
        _rows2 = []
        for x in _top5:
            code = str(x.get("gate_code") or "")
            row_pe = _gt_gates_cfg.get(code) if isinstance(_gt_gates_cfg.get(code), dict) else {}
            _comp = x.get("score_components") if isinstance(x.get("score_components"), dict) else {}
            _rows2.append(
                {
                    "gate_code": code,
                    "block_share": x.get("block_share"),
                    "overblocking_score": x.get("overblocking_score"),
                    "missed": _comp.get("missed_opportunity_score"),
                    "protective": _comp.get("protective_value"),
                    "why_now": x.get("why_now"),
                    "confidence": x.get("proposal_confidence"),
                    "current_mode": row_pe.get("mode", "—"),
                    "current_penalty": row_pe.get("penalty", "—"),
                }
            )
        if _rows2:
            st.dataframe(pd.DataFrame(_rows2), width="stretch", hide_index=True)
        else:
            st.caption("Chưa có sự kiện gate tunable trong cửa sổ (hoặc log trống).")

        st.markdown("**3) Auto tuning actions** (proposal gần nhất — Phase 2: confidence / sample / coverage)")
        _props = recent_proposals_from_store(limit=8)
        if _props:
            _prop_cols = []
            for _p in _props:
                _sc = _p.get("score_components") if isinstance(_p.get("score_components"), dict) else {}
                _prop_cols.append(
                    {
                        "gate_code": _p.get("gate_code"),
                        "proposal_confidence": _p.get("proposal_confidence") or _p.get("confidence"),
                        "sample_size": _p.get("sample_size"),
                        "followup_coverage": _p.get("followup_coverage"),
                        "overblocking_score": _p.get("overblocking_score"),
                        "reason_summary": (_p.get("reason_summary") or "")[:120],
                    }
                )
            st.dataframe(pd.DataFrame(_prop_cols), width="stretch", hide_index=True)
        else:
            st.caption("Chưa có proposal trong `storage/gate_tuning_store.json`. Chạy `report_gate_tuning_candidates.py` để sinh.")

        st.markdown("**4) Outcome by tier** (đóng lệnh — A/B/C từ `penalty_tier_at_entry`)")
        _pname = portfolios[0].name if portfolios else "Paper Portfolio"
        _tier_rep = tier_outcome_summary(db, portfolio_name=_pname, hours=168.0, fast_stop_minutes=15.0)
        if _tier_rep.get("error"):
            st.caption(_tier_rep["error"])
        else:
            _bt = _tier_rep.get("by_tier") or {}
            _abc_keys = frozenset({"A", "B", "C", "C?"})
            _abc = {k: v for k, v in _bt.items() if k in _abc_keys}
            st.dataframe(pd.DataFrame(_abc) if _abc else pd.DataFrame(), width="stretch")

        st.markdown("**5) Essential guardrails**")
        _max_slots = (
            int(_runtime_snap["max_concurrent_trades_effective"])
            if _runtime_snap and _runtime_snap.get("max_concurrent_trades_effective") is not None
            else int(settings.max_concurrent_trades)
        )
        _exq = _gt_af_root.get("exploration_quota") if isinstance(_gt_af_root.get("exploration_quota"), dict) else {}
        _ex_max = int(_exq.get("max_concurrent_exploration_positions") or 0)
        _ex_open = 0
        for _op in open_positions:
            try:
                _meta = _json_ess.loads(getattr(_op, "thesis_metadata_json", None) or "{}")
            except Exception:
                _meta = {}
            if isinstance(_meta, dict) and _meta.get("exploration_slot"):
                _ex_open += 1
        _daily_r_ess = 0.0
        _port0 = db.scalar(select(Portfolio).where(Portfolio.name == "Paper Portfolio"))
        if _port0:
            _t0 = datetime.combine(date.today(), time.min)
            _t1 = _t0 + timedelta(days=1)
            _closed_td = list(
                db.scalars(
                    select(Trade).where(
                        Trade.portfolio_id == _port0.id,
                        Trade.action == "close",
                        Trade.created_at >= _t0,
                        Trade.created_at < _t1,
                    )
                )
            )
            _daily_r_ess = sum_daily_realized_r_from_trades(_closed_td)
        _band = _af_snap.get("execution_band") if isinstance(_af_snap, dict) else None
        if _band is None:
            _band = _gt_flow.get("execution_band")
        h1, h2, h3, h4, h5 = st.columns(5)
        h1.metric("Open / max slots", f"{open_count} / {_max_slots}")
        h2.metric("Exploration open / quota", f"{_ex_open} / {_ex_max}" if _ex_max else f"{_ex_open} / —")
        h3.metric("Daily R (Paper, closes today)", f"{_daily_r_ess:+.2f} R")
        h4.metric("Bot edge band (last AF snap)", str(_band) if _band is not None else "—")
        h5.metric("Kill switch", "BẬT" if get_effective_kill_switch_enabled() else "TẮT")
    except Exception as _ess_e:
        st.caption(f"Essential ops / gate tuning: {_ess_e}")

    _SIZING_DETAIL_CODES = frozenset(
        {
            "BELOW_EXCHANGE_MIN_NOTIONAL",
            "BELOW_MIN_QTY",
            "ZERO_AFTER_STEP_ROUNDING",
            "BELOW_INTERNAL_MIN_TRADE_USD",
            "REDUCED_TOO_MUCH_BY_POLICY",
            "SIZING_CLASSIFY_UNEXPECTED_GE_MIN",
            "SIZE_TOO_SMALL_POST_SIZING",
        }
    )
    if recent_entry_events:
        wr = []
        for r in recent_entry_events:
            pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            detail = ""
            if (r.get("reason_code") or "").strip() == "BOT_EDGE_MIN_SCORE" and pl:
                detail = (
                    f"Rejected by bot-edge gate: score {pl.get('effective_signal_score')} "
                    f"vs required {pl.get('bot_edge_min_required')} ({pl.get('bot_edge_mode')})"
                )
            elif (r.get("reason_code") or "").strip() in {
                "MAX_CONCURRENT_TRADES_BUCKET",
                "MAX_CONCURRENT_TRADES",
            }:
                detail = "Risk reject: maximum concurrent trades reached for current bucket/scope."
            elif (r.get("reason_code") or "").strip() == "STOP_DISTANCE_TOO_TIGHT" and pl:
                detail = (
                    f"Stop floor: old_pct={pl.get('stop_distance_pct_old')} new_pct={pl.get('stop_distance_pct_new')} "
                    f"| planned_R old/new={pl.get('planned_r_old')}/{pl.get('planned_r_new')} "
                    f"| stage={pl.get('blocking_stage')}"
                )
            elif (r.get("reason_code") or "").strip() == "MR_NO_REVERSAL_CONFIRMATION" and pl:
                rd = pl.get("reversal_diagnostics") if isinstance(pl.get("reversal_diagnostics"), dict) else {}
                detail = (
                    f"MR reversal not confirmed: wick={rd.get('lower_wick_to_body')} "
                    f"recovery={rd.get('recovery_close_pct_of_range')} vol_spike={rd.get('volume_spike_ratio')} "
                    f"deceleration={rd.get('deceleration_ok')}"
                )
            elif (r.get("reason_code") or "").strip() == "NOTIONAL_CAPPED_BY_POLICY" and pl:
                nc = pl.get("notional_cap") if isinstance(pl.get("notional_cap"), dict) else {}
                detail = (
                    f"Notional capped: old={nc.get('old_size_usd')} cap={nc.get('cap_usd')} "
                    f"final={pl.get('final_size_usd')} min={pl.get('effective_min_trade_usd')}"
                )
            elif (r.get("reason_code") or "").strip() in _SIZING_DETAIL_CODES and pl:
                sizing_trace_payload = pl.get("sizing_trace") if isinstance(pl.get("sizing_trace"), dict) else {}
                sr = (
                    sizing_trace_payload.get("sizing_reject_classification")
                    if isinstance(sizing_trace_payload.get("sizing_reject_classification"), dict)
                    else {}
                )
                ex = (
                    sizing_trace_payload.get("exchange_qty_preview")
                    if isinstance(sizing_trace_payload.get("exchange_qty_preview"), dict)
                    else {}
                )
                diag = (
                    sizing_trace_payload.get("sizing_stage_diagnostics")
                    if isinstance(sizing_trace_payload.get("sizing_stage_diagnostics"), dict)
                    else {}
                )
                req = sr.get("required_min_usd")
                fin = sr.get("final_size_usd")
                stage = sr.get("blocking_stage") or ""
                if req is None and fin is None:
                    fin = sizing_trace_payload.get("post_all_modifiers_usd")
                detail = (
                    f"Sizing: final {fin} USD vs required min {req} USD | blocking_stage={stage}"
                    f" | ex min_notional={ex.get('exchange_min_notional')} min_qty={ex.get('min_qty')} "
                    f"step={ex.get('step_size')} rounded_qty={ex.get('rounded_qty')}"
                )
                if diag:
                    detail += (
                        f" | stages: base={diag.get('base_size_usd')} vol={diag.get('after_volatility_size_usd')} "
                        f"conf={diag.get('after_confidence_size_usd')} regime={diag.get('after_regime_size_usd')} "
                        f"dyn={diag.get('after_dynamic_sizing_usd')} policy={diag.get('after_policy_size_usd')}"
                    )
            _grow = row_from_decision_event(r)
            _grow["detail"] = detail
            wr.append(_grow)
        with st.expander("Worker: decision_log — entry_opened / entry_rejected (effective watchlist)", expanded=True):
            st.caption(
                "`BOT_EDGE_MIN_SCORE`: ngưỡng theo **mode** + **strategy** (`config/bot_edge_modes.v1.json` → `bot_edge_min_by_mode`). "
                "Post-sizing rejects (`BELOW_*`, `REDUCED_TOO_MUCH_BY_POLICY`, …): **detail** = final vs min, blocking_stage, exchange lot, stage USD."
            )
            st.dataframe(pd.DataFrame(wr), width="stretch")
    elif not recent_cycle_summaries:
        st.caption("Không đọc được decision_log hoặc chưa có dòng cho effective watchlist / cycle summary.")
    try:
        from core.observability.guardrail_metrics import compute_guardrail_metrics

        _gmet = compute_guardrail_metrics(
            db_session=db,
            portfolio_id=(portfolios[0].id if portfolios else None),
        )
        with st.expander("Guardrail effectiveness (24h / 7d) + MR report", expanded=False):
            st.caption(
                "Đếm từ `decision_log.jsonl` trong cửa sổ thời gian; fast stopout (DB) là proxy SL nhanh sau mở lệnh."
            )
            st.json(_gmet)
    except Exception as _gme:
        st.caption(f"Guardrail metrics: {_gme}")
    try:
        from core.observability.reject_summary import build_entry_reject_summary

        rsum = build_entry_reject_summary(limit=500, symbols=wl_set if wl_set else None)
        with st.expander("Phân loại entry_rejected (good / policy / sizing / noise dedupe)", expanded=False):
            st.caption(
                "**noise_reject_repeated** = số lần đã chặn ghi log trùng (theo `config/reject_log_dedupe.v1.json`). "
                "Gate CONTEXT_GATE_*, ENTRY_LOW_VOLUME_SPIKE, SCALE_IN_REJECTED giữ nguyên hành vi; chỉ giảm spam trong `decision_log.jsonl`."
            )
            st.json({"by_bucket": rsum.get("by_bucket"), "dedupe_suppressed_total": rsum.get("dedupe_suppressed_total")})
            if rsum.get("recent"):
                rr = []
                for r in rsum["recent"]:
                    rr.append(
                        {
                            "ts": r.get("ts"),
                            "symbol": r.get("symbol"),
                            "strategy": r.get("strategy_name"),
                            "reason_code": r.get("reason_code"),
                            "reject_bucket": r.get("reject_bucket"),
                        }
                    )
                st.dataframe(pd.DataFrame(rr), width="stretch")
    except Exception as _rs_e:
        st.caption(f"Reject summary: {_rs_e}")

    st.subheader("Re-entry analytics (Adaptive Gate v1)")
    st.caption(
        "Từ `decision_log.jsonl`: phân phối quyết định gate, cooldown base vs effective, breakdown strategy/symbol. "
        "Win rate **allow_strict** cần `open_trade_id` trên `entry_opened` (deploy mới) + DB. Replay forward: long-only, 1h klines."
    )
    try:
        from core.observability.reentry_analytics import (
            aggregate_reentry_metrics,
            build_reentry_report,
            filter_rows_by_window,
            load_decision_log_rows,
            reentry_raw_log_table,
            row_has_reentry_fields,
        )

        _re_rows = load_decision_log_rows()
        _pid0 = portfolios[0].id if portfolios else None
        _re_24 = aggregate_reentry_metrics(_re_rows, hours=24)
        _re_7d = aggregate_reentry_metrics(_re_rows, hours=24 * 7)
        _rep24 = build_reentry_report(hours=24, rows=_re_rows, db=db, portfolio_id=_pid0)
        _assess = _rep24.get("adaptive_reentry_assessment") or {}
        _ver = str(_assess.get("adaptive_reentry_assessment") or "insufficient_sample")
        _conf = str(_assess.get("confidence") or "")
        st.markdown("**Kết luận vận hành (24h)**")
        _assess_body = f"**{_ver}** ({_conf})" if _conf else f"**{_ver}**"
        if _ver == "healthy":
            st.success(_assess_body)
        elif _ver in ("too_strict", "too_loose"):
            st.warning(_assess_body)
        else:
            st.info(_assess_body)
        for _ln in _assess.get("reasons") or []:
            st.caption(_ln)
        with st.expander("Chi tiết inputs đánh giá", expanded=False):
            st.json(_assess.get("inputs_used") or {})

        _fam = _rep24.get("by_strategy_family") or {}
        _fam_rows = []
        for _sk, _fv in _fam.items():
            if not isinstance(_fv, dict):
                continue
            _fa = _fv.get("adaptive_reentry_assessment") or {}
            _agg = _fv.get("aggregate") or {}
            _sp = _fv.get("strict_performance") or {}
            _fam_rows.append(
                {
                    "family": _fv.get("label"),
                    "strategy_name": _sk,
                    "verdict": _fa.get("adaptive_reentry_assessment"),
                    "confidence": _fa.get("confidence"),
                    "reentry_events": _agg.get("reentry_annotated_events"),
                    "allow_strict_closed": (
                        int(_sp.get("allow_strict_win") or 0)
                        + int(_sp.get("allow_strict_loss") or 0)
                        + int(_sp.get("allow_strict_be") or 0)
                    ),
                    "strict_win_rate": _sp.get("allow_strict_win_rate"),
                }
            )
        if _fam_rows:
            st.markdown("**Theo strategy (MR / trend / breakout / sweep)**")
            st.dataframe(pd.DataFrame(_fam_rows), width="stretch")
            with st.expander("Gợi ý chi tiết theo từng strategy", expanded=False):
                for _sk, _fv in _fam.items():
                    if not isinstance(_fv, dict):
                        continue
                    _fa = _fv.get("adaptive_reentry_assessment") or {}
                    st.markdown(f"**{_fv.get('label')}** (`{_sk}`) → `{_fa.get('adaptive_reentry_assessment')}`")
                    for _r in _fa.get("reasons") or []:
                        st.caption(_r)
                    st.json(
                        {
                            "decision_distribution": (_fv.get("aggregate") or {}).get("decision_distribution"),
                            "strict_performance": _fv.get("strict_performance"),
                            "forward_replay": _fv.get("forward_replay"),
                        }
                    )

        ra1, ra2, ra3 = st.columns(3)
        with ra1:
            st.metric("Sự kiện có re-entry fields (24h)", int(_re_24.get("reentry_annotated_events") or 0))
        with ra2:
            st.metric("Sự kiện có re-entry fields (7d)", int(_re_7d.get("reentry_annotated_events") or 0))
        with ra3:
            _dd = _re_24.get("decision_distribution") or {}
            st.metric("allow_strict (24h, log)", int(_dd.get("allow_strict", 0)))

        st.markdown("**§A — Phân phối quyết định**")
        c24, c7 = st.columns(2)
        with c24:
            st.caption("24h")
            st.json(_re_24.get("decision_distribution") or {})
        with c7:
            st.caption("7d")
            st.json(_re_7d.get("decision_distribution") or {})

        st.markdown("**§A — Strict & cooldown**")
        _strict = _rep24.get("strict_performance") or {}
        sb1, sb2, sb3 = st.columns(3)
        sb1.metric("allow_strict_total (24h)", int((_strict or {}).get("allow_strict_total") or 0))
        wr = (_strict or {}).get("allow_strict_win_rate")
        sb2.metric("allow_strict_win_rate", f"{float(wr):.2%}" if wr is not None else "—")
        sb3.metric("pending / no trade_id", int((_strict or {}).get("allow_strict_pending_or_no_trade_id") or 0))
        st.json(
            {
                "24h": _re_24.get("cooldown_stats") or {},
                "7d": _re_7d.get("cooldown_stats") or {},
            }
        )

        _do_re_replay = st.checkbox(
            "Chạy forward replay (block + long, Binance 1h, tối đa 40)",
            value=False,
            key="reentry_forward_replay",
        )
        if _do_re_replay:
            try:
                from core.market_data.client import get_klines_1h

                _fr = build_reentry_report(
                    hours=24,
                    rows=_re_rows,
                    db=db,
                    portfolio_id=_pid0,
                    fetch_klines=lambda sym, lim: get_klines_1h(sym, limit=lim),
                    replay_max=40,
                )
                st.markdown("**Kết luận sau replay**")
                _a2 = _fr.get("adaptive_reentry_assessment") or {}
                st.json(_a2)
                st.json(
                    {
                        "missed_continuation_rate": _fr.get("missed_continuation_rate"),
                        "revenge_prevention_rate": _fr.get("revenge_prevention_rate"),
                        "forward_replay": _fr.get("forward_replay"),
                    }
                )
                with st.expander("by_strategy_family (đã replay)", expanded=False):
                    st.json(_fr.get("by_strategy_family") or {})
            except Exception as _re_pl_e:
                st.caption(f"Replay: {_re_pl_e}")
        else:
            st.caption("Bật checkbox để ước lượng missed_continuation / revenge_prevention (24h, block decisions).")

        st.markdown("**§B — Histogram cooldown effective (24h)**")
        _eff: list[float] = []
        for r in filter_rows_by_window(_re_rows, hours=24):
            pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            if not row_has_reentry_fields(r):
                continue
            v = pl.get("cooldown_effective_seconds")
            if v is not None:
                try:
                    _eff.append(float(v))
                except (TypeError, ValueError):
                    pass
        if len(_eff) >= 3:
            s = pd.Series(_eff, name="cooldown_effective_s")
            try:
                bins = min(10, max(3, len(set(_eff))))
                hist = pd.cut(s, bins=bins).value_counts().sort_index()
                st.bar_chart(hist.astype(float))
            except Exception:
                st.bar_chart(s.value_counts().sort_index().head(20))
        else:
            st.caption("Chưa đủ mẫu cooldown_effective_seconds trong 24h.")

        st.markdown("**§C — Strategy / symbol / exit reason (24h)**")
        t1, t2 = st.columns(2)
        with t1:
            st.json({"by_strategy": _re_24.get("by_strategy") or {}})
        with t2:
            st.json(
                {
                    "top_symbols": _re_24.get("top_symbols") or [],
                    "by_previous_exit_reason": _re_24.get("by_previous_exit_reason") or {},
                }
            )

        with st.expander("§D — Raw log (re-entry fields, 24h)", expanded=False):
            st.dataframe(pd.DataFrame(reentry_raw_log_table(_re_rows, hours=24, max_rows=100)), width="stretch")
    except Exception as _re_dash_e:
        st.caption(f"Re-entry analytics: {_re_dash_e}")

    st.subheader("MR tradability validation (clamp + adaptive cooldown)")
    st.caption(
        "Cohort từ `entry_opened` (mean_reversion) + join đóng lệnh DB theo `open_trade_id`. "
        "CLI: `python scripts/report_mr_tradability_validation.py` — "
        "`docs/v9/validation_after_mr_tradability_fix.md` — "
        "**Chính sách quyết định (advisory):** `docs/v9/mr_tradability_decision_policy.md` — "
        "**Fingerprint + attribution:** `docs/v9/mr_tradability_config_fingerprint_and_attribution.md`."
    )
    try:
        from core.observability.mr_tradability_validation import build_mr_tradability_validation_report

        _mr_tv_pf = portfolios[0].name if portfolios else "Paper Portfolio"
        _mr_tv = build_mr_tradability_validation_report(db, portfolio_name=_mr_tv_pf)
        st.caption(_mr_tv.get("cohort_note", ""))
        with st.expander("Config fingerprint (current, report-time)", expanded=False):
            st.json(_mr_tv.get("config_fingerprint") or {})
        _mr_w = _mr_tv.get("windows") or {}
        _ca24 = (_mr_w.get("24h") or {}).get("compressor_attribution") or {}
        _ca7 = (_mr_w.get("7d") or {}).get("compressor_attribution") or {}
        st.markdown("**Top compressor stages** (MR `entry_rejected` sizing trace)")
        _col_top_a, _col_top_b = st.columns(2)
        with _col_top_a:
            st.caption("24h")
            st.json(
                {
                    "top_primary_compressor_stages": _ca24.get("top_primary_compressor_stages") or [],
                    "top_first_stage_below_tradable": _ca24.get("top_first_stage_below_tradable") or [],
                }
            )
        with _col_top_b:
            st.caption("7d")
            st.json(
                {
                    "top_primary_compressor_stages": _ca7.get("top_primary_compressor_stages") or [],
                    "top_first_stage_below_tradable": _ca7.get("top_first_stage_below_tradable") or [],
                }
            )
        _mr_ov = _mr_tv.get("overall_recommendation") or {}
        _mr_st = str(_mr_ov.get("status") or "watch")
        if _mr_st == "healthy":
            st.success(f"**Advisory status: healthy** (window: `{_mr_ov.get('source_window')}`) — chỉ gợi ý, không tự sửa config.")
        elif _mr_st == "warning":
            st.warning(
                f"**Advisory status: warning** (window: `{_mr_ov.get('source_window')}`) — xem lý do và suggested moves bên dưới."
            )
        else:
            st.info(f"**Advisory status: watch** (window: `{_mr_ov.get('source_window')}`) — chờ thêm mẫu hoặc theo dõi.")
        with st.expander("Overall recommendation (advisory only)", expanded=_mr_st != "healthy"):
            st.json(_mr_ov)
        _col_mr_a, _col_mr_b = st.columns(2)
        with _col_mr_a:
            st.markdown("**24h**")
            st.json(_mr_w.get("24h") or {})
        with _col_mr_b:
            st.markdown("**7d**")
            st.json(_mr_w.get("7d") or {})
        _mr_gw: list[str] = []
        for _mr_wv in _mr_w.values():
            for _mr_g in _mr_wv.get("guardrails") or []:
                _mr_gw.append(str(_mr_g.get("message") or _mr_g))
        if _mr_gw:
            st.warning("Guardrails: " + " | ".join(_mr_gw))
    except Exception as _mr_tv_e:
        st.caption(f"MR tradability validation: {_mr_tv_e}")

    st.subheader("MR filter — decision-grade analytics")
    try:
        from core.observability.mr_entry_analytics import (
            forward_replay_summary,
            iter_mr_reject_rows,
            near_miss_table,
            summarize_mr_rejects,
        )
        from core.observability.mr_decision_scorecard import build_mr_decision_scorecard, near_miss_regime_breakdown
        from core.analytics.mr_profit_audit import mr_closed_trades_audit
        from core.market_data.client import get_klines_1h, get_quotes_with_fallback
        from core.risk.mr_experiment_config import experiment_applies_for_cycle, load_mr_experiments_config
        from core.risk.mr_experiment_governance import build_mr_experiment_governance
        from core.risk.candidate_quality import load_candidate_quality_config

        _mr_rows = iter_mr_reject_rows()
        _mr_sum = summarize_mr_rejects(_mr_rows)
        _nm_syms = {
            str(r.get("symbol") or "").strip().upper()
            for r in _mr_rows[-500:]
            if str(r.get("symbol") or "").strip()
        }
        _nm_quotes: dict[str, float] = {}
        if _nm_syms:
            try:
                _nq = get_quotes_with_fallback(list(_nm_syms)[:80])
                _nm_quotes = {k.upper(): float(v.percent_change_24h) for k, v in _nq.items()}
            except Exception:
                _nm_quotes = {}
        _nm_tbl = near_miss_table(_mr_rows, max_rows=250, quotes_change_24h=_nm_quotes or None)

        _live_bin = get_effective_enable_live_binance_futures() and bool(
            (getattr(settings, "binance_api_key", None) or "").strip()
            and (getattr(settings, "binance_api_secret", None) or "").strip()
        )
        _mr_exp_on = experiment_applies_for_cycle(is_live_binance_execution=_live_bin)
        _mr_exp_raw = load_mr_experiments_config()
        _cq = load_candidate_quality_config()
        _base_mr = (_cq.get("min_candidate_r_multiple_by_strategy") or {}).get("mean_reversion")
        if _base_mr is None:
            _base_mr = _cq.get("min_candidate_r_multiple")

        c1, c2, c3 = st.columns(3)
        c1.metric("MR reject 24h (low R)", _mr_sum.get("count_24h", {}).get("CANDIDATE_LOW_PLANNED_R", 0))
        c2.metric("MR reject 24h (no reversal)", _mr_sum.get("count_24h", {}).get("MR_NO_REVERSAL_CONFIRMATION", 0))
        c3.metric("MR experiment active (paper)", "yes" if _mr_exp_on else "no")

        _do_scorecard = st.checkbox(
            "Chạy MR decision scorecard (forward replay Binance, tối đa 80 reject / 7d)",
            value=False,
            key="mr_scorecard_replay",
        )
        _ev_timeout = st.checkbox(
            "EV strict: gồm timeout (mark-to-close trên nến cuối window)",
            value=False,
            key="mr_ev_include_timeout",
        )
        _sc = None
        if _do_scorecard:
            _sc = build_mr_decision_scorecard(
                _mr_rows,
                fetch_klines=lambda sym, lim: get_klines_1h(sym, limit=lim),
                max_replays=80,
                ev_include_timeout_mark_to_market=_ev_timeout,
            )
            _hl = (_sc.get("highlights") or {})
            if _hl.get("likely_too_strict_low_r_gate") or _hl.get("likely_too_strict_reversal_gate"):
                st.warning(_hl.get("likely_too_strict_detail") or "Tín hiệu: rule có thể đang quá chặt (missed winner cao).")
            if _hl.get("protective_filter_low_r"):
                st.success(_hl.get("protective_filter_detail") or "Filter low-R đang bảo vệ tốt (good reject cao).")

            _score_rows = []
            for _k, _v in (_sc.get("reject_types") or {}).items():
                if not isinstance(_v, dict):
                    continue
                _score_rows.append(
                    {
                        "reject_type": _v.get("reject_type", _k),
                        "count_24h": _v.get("count_24h"),
                        "count_7d": _v.get("count_7d"),
                        "replay_n": _v.get("replay_sample_size"),
                        "good_reject_rate": _v.get("good_reject_rate"),
                        "missed_winner_rate": _v.get("missed_winner_rate"),
                        "ambiguous_rate": _v.get("ambiguous_rate"),
                        "neither_rate": _v.get("neither_rate"),
                        "avg_bars_to_outcome": _v.get("avg_bars_to_outcome"),
                    }
                )
            if _score_rows:
                st.markdown("**MR reject scorecard (replay)**")
                st.dataframe(pd.DataFrame(_score_rows), width="stretch")

            _ev = _sc.get("ev_summary") or {}
            _ev_by_rc = _ev.get("by_reject_type") or {}
            _ev_rows = []
            for _erk, _erv in _ev_by_rc.items():
                if not isinstance(_erv, dict):
                    continue
                _st = _erv.get("strict") or {}
                _co = _erv.get("conservative") or {}
                _ev_rows.append(
                    {
                        "reject_type": _erk,
                        "strict_n": _st.get("sample_size"),
                        "expected_r_strict": _st.get("expected_r_if_taken"),
                        "avg_mfe_strict": _st.get("avg_mfe_r"),
                        "avg_mae_strict": _st.get("avg_mae_r"),
                        "assessment_strict": _st.get("assessment"),
                        "cons_n": _co.get("sample_size"),
                        "expected_r_conservative": _co.get("expected_r_if_taken"),
                        "assessment_conservative": _co.get("assessment"),
                    }
                )
            if _ev_rows:
                st.markdown("**MR expected R if taken (EV — Phase 1)**")
                st.caption(
                    "Strict: ambiguous → loại khỏi mean; timeout/neither → loại trừ nếu không tick checkbox phía trên. "
                    "Conservative: ambiguous = 0R, timeout = mark-to-close."
                )
                st.dataframe(pd.DataFrame(_ev_rows), width="stretch")
                _glo = (_ev.get("global") or {}).get("strict") or {}
                if int(_glo.get("sample_size") or 0) >= 8 and _glo.get("assessment") == "positive_ev_if_taken":
                    st.info(
                        "Global strict EV dương — xem kết hợp với missed_winner_rate ở scorecard trước khi nới rule."
                    )

            _cap = _sc.get("capital_impact_summary") or {}
            _cap_by = _cap.get("by_reject_type") or {}
            _cap_rows = []
            for _crk, _crv in _cap_by.items():
                if not isinstance(_crv, dict):
                    continue
                _cst = _crv.get("strict") or {}
                _cco = _crv.get("conservative") or {}
                _cap_rows.append(
                    {
                        "reject_type": _crk,
                        "n_sized_strict": _cst.get("sample_size_with_sizing"),
                        "missing_sizing": _cst.get("missing_sizing_fraction_rows"),
                        "expected_equity_strict": _cst.get("expected_equity_impact_if_taken"),
                        "assessment_strict": _cst.get("assessment"),
                        "n_sized_cons": _cco.get("sample_size_with_sizing"),
                        "expected_equity_conservative": _cco.get("expected_equity_impact_if_taken"),
                    }
                )
            if _cap_rows:
                st.markdown("**MR capital impact (Phase 2 — expected equity if taken)**")
                st.caption(
                    "≈ mean(realized_R × risk_fraction). Cần `mr_reject_sizing_snapshot` trong payload (reject mới sau deploy). "
                    "Log cũ → cột sizing = 0 / thiếu."
                )
                st.dataframe(pd.DataFrame(_cap_rows), width="stretch")
                _pr = _cap.get("priority_if_positive_ev_strict") or []
                if _pr:
                    st.markdown("**Ưu tiên xem (strict equity impact, giảm dần)**")
                    st.dataframe(pd.DataFrame(_pr[:8]), width="stretch")

            _buck = _sc.get("planned_r_buckets_low_r_only") or {}
            if _buck:
                st.markdown("**Low planned R — missed_winner_rate theo bucket**")
                _br = []
                for _bk, _bv in _buck.items():
                    if isinstance(_bv, dict):
                        _br.append(
                            {
                                "bucket": _bk,
                                "replay_n": _bv.get("replay_sample_in_bucket"),
                                "missed_winner_rate": _bv.get("missed_winner_rate"),
                                "good_reject_rate": _bv.get("good_reject_rate"),
                            }
                        )
                st.dataframe(pd.DataFrame(_br), width="stretch")
            _reg = _sc.get("by_regime") or {}
            if _reg:
                st.markdown("**Theo regime (replay + count log 24h/7d)**")
                _rr = []
                for _rk, _rv in _reg.items():
                    if isinstance(_rv, dict):
                        _rr.append(
                            {
                                "regime": _rk,
                                "count_24h": _rv.get("count_24h"),
                                "count_7d": _rv.get("count_7d"),
                                "replay_n": _rv.get("replay_sample_size"),
                                "missed_winner_rate": _rv.get("missed_winner_rate"),
                                "good_reject_rate": _rv.get("good_reject_rate"),
                            }
                        )
                st.dataframe(pd.DataFrame(_rr), width="stretch")

            _gov = build_mr_experiment_governance(
                scorecard=_sc,
                is_live_binance_execution=_live_bin,
                base_mr_min_mean_reversion=float(_base_mr) if _base_mr is not None else None,
            )
            st.markdown("**Experiment governance**")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "experiment_active": _gov.get("experiment_active"),
                            "applies_runtime": _gov.get("experiment_applies_runtime"),
                            "paper_guard_respected": _gov.get("paper_only_guard_respected"),
                            "promote": _gov.get("promote_recommendation"),
                            "detail": _gov.get("promote_detail"),
                        }
                    ]
                ),
                width="stretch",
            )
            with st.expander("Scorecard JSON đầy đủ", expanded=False):
                st.json(_sc)
            with st.expander("Governance JSON đầy đủ", expanded=False):
                st.json(_gov)

        with st.expander("MR experiment config (config/mr_experiments.v1.json)", expanded=False):
            st.caption(
                "Mặc định **không** có file → experiment tắt. Copy `config/mr_experiments.v1.example.json` → "
                "`mr_experiments.v1.json`, bật `enabled` + chỉ chạy paper khi `require_paper_execution=true`."
            )
            st.json(_mr_exp_raw)

        with st.expander("MR rejects — đếm 24h/7d + replay đơn giản (legacy)", expanded=False):
            st.json(_mr_sum)
            _do_replay = st.checkbox(
                "Forward replay legacy (tối đa 30)",
                value=False,
                key="mr_replay_legacy",
            )
            if _do_replay:
                _fr = forward_replay_summary(
                    _mr_rows,
                    fetch_klines=lambda sym, lim: get_klines_1h(sym, limit=lim),
                    max_replays=30,
                )
                st.json(_fr)

        with st.expander("Near-miss candidates (7d)", expanded=True):
            st.caption(
                "Các lần bị chặn gần đây: planned_R, min_required_R, khoảng cách ngưỡng, reversal flags, regime, %24h."
            )
            if _nm_tbl:
                st.dataframe(pd.DataFrame(_nm_tbl), width="stretch")
                _nmr = near_miss_regime_breakdown(_nm_tbl)
                if _nmr:
                    st.markdown("**Near-miss theo regime × reason**")
                    st.dataframe(pd.DataFrame(_nmr), width="stretch")
            else:
                st.caption("Chưa có dòng MR reject trong decision_log.")

        with st.expander("Profit layer — MR đã đóng (DB + journal + move_sl log)", expanded=False):
            _pa = mr_closed_trades_audit(db, portfolio_name="Paper Portfolio", limit=120)
            st.json(_pa.get("summary", {}))
            if _pa.get("rows"):
                st.dataframe(pd.DataFrame(_pa["rows"]), width="stretch")
    except Exception as _mr_dash_e:
        st.caption(f"MR analytics: {_mr_dash_e}")

    st.subheader("Brain V4 (P1 trace)")
    try:
        with SessionLocal() as _db_br:
            from core.brain.persistence import fetch_latest_cycle_summary

            _bundle = fetch_latest_cycle_summary(_db_br)
        if _bundle and "error" not in _bundle:
            _cyc = _bundle.get("cycle") or {}
            _cid = str(_cyc.get("id") or "")
            _mkt = str(_cyc.get("market_decision_trace_id") or "")
            st.caption(
                f"Cycle `{_cid[:8]}…` — started {_cyc.get('started_at')} — "
                f"market_trace `{_mkt[:8]}…` — hash `{str(_cyc.get('config_hash_v4') or '')[:16]}…`"
            )
            _pols = _bundle.get("policy_mode_events") or []
            if _pols:
                st.markdown("**Policy (tick gần nhất)**")
                st.json(_pols[-1])
            st.caption(
                f"Inference: {len(_bundle.get('state_inference_events') or [])} | "
                f"CP: {len(_bundle.get('change_point_events') or [])} | "
                f"Reflex: {len(_bundle.get('reflex_action_events') or [])}"
            )
            with st.expander("Full cycle bundle", expanded=False):
                st.json(_bundle)
        else:
            st.caption("Chưa có bản ghi brain cycle (Worker + `p1.persistence.enabled` sẽ ghi DB).")
    except Exception as _e:
        st.caption(f"Không đọc brain trace: {_e}")

    try:
        from core.brain.p2_dashboard_ui import render_brain_p2_sections

        render_brain_p2_sections(SessionLocal, portfolio_name="Paper Portfolio")
    except Exception as _e:
        st.caption(f"Brain P2 dashboard: {_e}")

    if signals_now:
        st.info(
            f"Có **{len(signals_now)}** dòng ứng viên trong scope **`{_runtime_single_strategy or 'tất cả'}`** "
            "(không phải lệnh đã phê duyệt). Xem bảng **Ứng viên / pipeline** bên dưới."
        )
    else:
        st.info(
            f"Không có ứng viên trong scope **`{_runtime_single_strategy or 'tất cả'}`** (regime + điều kiện chiến lược). "
            "Worker cũng sẽ không có candidate ở bước evaluate cho strategy đang bật."
        )
    # Trang thai risk engine
    daily_realized = round(sum(t.pnl_usd for t in trades if t.action == "close" and t.created_at and t.created_at.date() == date.today()), 2) if trades else 0
    daily_limit = -settings.default_capital_usd * settings.max_daily_loss_pct
    _mc_risk = (
        int(_runtime_snap["max_concurrent_trades_effective"])
        if _runtime_snap and _runtime_snap.get("max_concurrent_trades_effective") is not None
        else int(settings.max_concurrent_trades)
    )
    slots_left = max(0, _mc_risk - open_count)
    st.markdown("**Risk engine:** " + (
        f"Còn {slots_left} slot được mở lệnh ({open_count}/{_mc_risk}, sau bot_edge). "
        f"Daily PnL = {daily_realized} USD (nếu ≤ {daily_limit:.0f} sẽ TỪ CHỐI mở thêm). "
        + ("Đang an toàn, có thể mở thêm." if slots_left > 0 and daily_realized > daily_limit else "Gần hoặc đã chạm ngưỡng.")
    ))
    with st.expander("Giải thích dòng Risk engine"):
        st.markdown("""
**Còn X slot được mở lệnh (Y/Z)**  
- **Z** = số lệnh tối đa được phép mở cùng lúc (cấu hình `MAX_CONCURRENT_TRADES`, mặc định 3).  
- **Y** = số lệnh đang mở hiện tại.  
- **X** = Z − Y = số “chỗ trống” còn lại. Nếu **X = 0** thì đã đủ 3/3 lệnh, hệ thống **không cho mở lệnh mới** cho đến khi đóng ít nhất một lệnh.

**Daily PnL và ngưỡng −30**  
- **Daily PnL** = tổng lãi/lỗ đã thực hiện (đóng lệnh) trong ngày.  
- **Ngưỡng** = −30 USD (từ vốn 1000 × 3% = 30). Nếu Daily PnL **≤ −30** thì hệ thống **từ chối mở thêm lệnh** đến hết ngày để tránh gồng lỗ.

**“Gần hoặc đã chạm ngưỡng”**  
Hiển thị khi: không còn slot (X = 0) **hoặc** Daily PnL đã ≤ ngưỡng. Lúc đó risk engine đang **chặn** không cho mở lệnh mới.  
**“Đang an toàn, có thể mở thêm”** khi vẫn còn slot và Daily PnL chưa chạm ngưỡng.
        """)

    # ---- Hệ thống tự động ----
    _cycle_sec = max(5, getattr(settings, "cycle_interval_seconds", 10))
    st.subheader("Hệ thống tự động")
    st.markdown(f"""
Hệ thống **tự quyết định** khi nào làm việc gì — chỉ cần **chạy Worker** (vd. `run_all.bat` hoặc `python apps/worker/runner.py`). Không cần bấm nút trên Dashboard.

| Công việc | Chu kỳ | Mô tả |
|-----------|--------|--------|
| **Cycle (quét tín hiệu, mở/đóng lệnh)** | Mỗi **{_cycle_sec}s** | Lấy watchlist, regime + chiến lược, risk → mở lệnh nếu có tín hiệu và còn slot; kiểm tra SL/TP và đóng lệnh. |
| **Phân tích tình huống (AI)** | Mỗi **15 phút** | Phân tích AI cho symbol đang có vị thế (hoặc 1 symbol watchlist); gửi Telegram nếu cấu hình. |
| **Phân tích nến 1h đặc biệt (AI)** | Mỗi **giờ** (phút 5) | Khi nến 1h có body lớn hoặc volume spike → gọi AI và gửi Telegram. |
| **Báo cáo ngày** | **23:55** mỗi ngày | Tổng kết PnL, gợi ý; gửi Telegram. |

Dashboard chỉ **xem** tín hiệu và lệnh theo dữ liệu hiện tại; việc **mở/đóng lệnh** và **phân tích AI** do Worker thực hiện tự động.
    """)
    st.caption("Thao tác thủ công (Chạy cycle ngay, Phân tích tình huống theo symbol) nằm trong mục **Thao tác thủ công (nâng cao)** bên dưới — dùng khi cần can thiệp nhanh.")

    # ---- Gợi ý token có dấu hiệu vào lệnh (scout top 10) ----
    st.subheader("Gợi ý token có dấu hiệu vào lệnh (top 10)")
    st.caption(
        "Khi watchlist (vd. BTC, SIREN) không có tín hiệu tốt, quét top token theo volume 24h từ Binance, "
        "chạy regime + chiến lược, chấm điểm và lấy top 10 gợi ý. Có thể thêm vào watchlist để theo dõi."
    )
    if "scout_results" not in st.session_state:
        st.session_state["scout_results"] = None
    if st.button("Quét token có dấu hiệu (top 10)", key="run_scout"):
        with st.spinner("Đang lấy top symbol theo volume và chạy regime + chiến lược..."):
            try:
                from core.discovery.signal_scout import scan_candidates
                st.session_state["scout_results"] = scan_candidates(
                    top_universe=100,
                    min_volume_usd=500_000,
                    result_top_n=10,
                )
            except Exception as e:
                st.error(f"Lỗi khi quét: {e}")
                st.session_state["scout_results"] = None
    scout_results = st.session_state.get("scout_results")
    if scout_results:
        current_wl = set(get_watchlist())
        for r in scout_results:
            sig = r.best_signal
            side_label = "LONG" if sig.side == "long" else "SHORT"
            in_wl = r.symbol in current_wl
            col1, col2, col3 = st.columns([3, 1, 1])
            with col1:
                st.markdown(
                    f"**{r.symbol}** — {side_label} · {sig.strategy_name} · regime **{r.regime}** · "
                    f"confidence {sig.confidence:.2f} · điểm **{r.score:.1f}** · 24h {r.quote.percent_change_24h:+.1f}% · vol {r.quote.volume_24h/1e6:.1f}M"
                )
            with col2:
                if st.button("Thêm vào watchlist", key=f"add_scout_{r.symbol}", disabled=in_wl):
                    new_wl = get_watchlist() + [r.symbol] if r.symbol not in current_wl else get_watchlist()
                    set_watchlist(new_wl)
                    st.success(f"Đã thêm {r.symbol}.")
                    st.rerun()
            with col3:
                if in_wl:
                    st.caption("Đã trong watchlist")
        if scout_results and st.button("Thêm tất cả top 10 vào watchlist", key="add_all_scout"):
            new_wl = list(current_wl)
            for r in scout_results:
                if r.symbol not in new_wl:
                    new_wl.append(r.symbol)
            set_watchlist(new_wl)
            st.success("Đã thêm tất cả vào watchlist.")
            st.rerun()
    elif scout_results is not None and len(scout_results) == 0:
        st.info("Không tìm thấy token nào có tín hiệu trong top 100 theo volume. Thử lại sau hoặc giảm ngưỡng.")

    # ---- MR-only opportunity source + watchlist fitness ----
    if (get_effective_single_strategy_mode() or "").strip() == "mean_reversion":
        st.subheader("MR-only Opportunity Scanner")
        if mr_dynamic_enabled:
            st.caption(
                f"Dynamic shortlist đang bật. Manual watchlist: {len(watchlist)} symbol | "
                f"MR shortlist: {len(mr_dynamic_symbols)} symbol | Active watchlist: {len(active_watchlist)} symbol."
            )
        try:
            _mr_rows = scan_mr_candidates(
                cfg=mr_cfg,
                available_cash=float(getattr(settings, "default_capital_usd", 1000.0) or 1000.0),
                capital_usd_for_risk=float(getattr(settings, "default_capital_usd", 1000.0) or 1000.0),
                risk_pct=float(getattr(settings, "default_risk_pct", 0.01) or 0.01),
            )
        except Exception:
            _mr_rows = []
        if _mr_rows:
            st.dataframe(pd.DataFrame(_mr_rows), width="stretch")
        else:
            st.info("Scanner chưa tìm thấy MR candidate executable trong top-volume hiện tại.")

        st.subheader("Watchlist Fitness (MR-only)")
        _fit_rows = watchlist_mr_fitness(active_watchlist, cfg=mr_cfg)
        if _fit_rows:
            st.dataframe(pd.DataFrame(_fit_rows), width="stretch")
        else:
            st.caption("Chưa có dữ liệu fitness cho active watchlist.")

    # ---- Performance metrics ----
    portfolio_id = portfolios[0].id if portfolios else None
    metrics = compute_metrics(db, portfolio_id)
    st.subheader("Performance metrics")
    m1, m2, m3, m4, m5, m6, m7, m8 = st.columns(8)
    m1.metric("Win rate", f"{metrics['win_rate']*100:.1f}%")
    m2.metric("Profit factor", f"{metrics['profit_factor']:.2f}")
    m3.metric("Expectancy (USD)", f"{metrics['expectancy_usd']:.2f}")
    m4.metric("Max drawdown %", f"{metrics['max_drawdown_pct']:.1f}%")
    m5.metric("Total trades", metrics["total_trades"])
    m6.metric("Tổng lời/lỗ (USD)", f"{metrics['total_pnl_usd']:,.2f}")
    if metrics.get("avg_r_trusted"):
        m7.metric("Avg R (trusted)", f"{metrics.get('avg_r_multiple', 0):.2f}")
    else:
        m7.metric("Avg R (trusted)", "—", help="Chưa có lệnh đóng với R hợp lệ (cần realized_r_multiple + risk metadata open+close). Avg R không hiển thị số gây hiểu nhầm.")
    st.caption(
        f"Avg R chỉ hiển thị khi có mẫu hợp lệ — valid/total: {metrics.get('valid_r_trade_count', 0)}/{metrics.get('total_trades', 0)} "
        f"(invalid={metrics.get('invalid_r_trade_count', 0)}, {metrics.get('percent_valid_r_trades', 0):.1f}% valid) | "
        f"sync/reconcile trades: {metrics.get('sync_reconcile_trade_count', 0)}"
    )
    m8.metric("Sharpe (sim)", f"{metrics.get('sharpe_simulated', 0):.2f}")

    # ---- Chiến lược đang đánh (from open positions) ----
    st.subheader("Chiến lược đang đánh")
    if open_positions:
        by_strategy = {}
        for p in open_positions:
            by_strategy[p.strategy_name] = by_strategy.get(p.strategy_name, 0) + 1
        st.write(", ".join(f"{k}: {v} lệnh" for k, v in by_strategy.items()))
    else:
        st.caption("Không có lệnh mở.")
        if get_effective_enable_live_binance_futures() and bool((getattr(settings, "binance_api_key", None) or "").strip() and (getattr(settings, "binance_api_secret", None) or "").strip()):
            st.caption("💡 **Binance thật đang bật:** Lệnh được tạo tự động khi **Worker đang chạy** (run_all.bat / python apps/worker/runner.py). Chỉ cần chạy Worker, hệ thống tự quyết định mở/đóng theo tín hiệu và risk.")

    # ---- Phân tích điểm vào lệnh (vùng vào, xác suất, tỷ lệ R) — từ ứng viên strategy ----
    st.subheader("Phân tích ứng viên (chưa = lệnh Worker đã duyệt)")
    _scope_txt = _runtime_single_strategy or "tất cả strategy"
    st.info(
        f"**Phạm vi runtime:** ứng viên ở đây chỉ gồm strategy mà Worker đang chạy — hiện tại: **`{_scope_txt}`**. "
        "Không hiển thị trend/breakout khi đang MR-only."
    )
    st.caption(
        "Heuristic từ **ứng viên strategy** (evaluate + klines 1h). **Không** thay thế volatility guard / context gates / risk. "
        "Telegram từ Worker vẫn phụ thuộc cycle thật."
    )
    with st.expander("💡 Hệ thống (rule) vs AI: tại sao có thể khác nhau? Khi nào nên nghe theo?"):
        st.markdown("""
- **Bảng ứng viên** (long/short, vùng vào, R): **chỉ** regime + `strategy.evaluate` với nến 1h (25 bar) giống Worker ở bước sinh signal. Xác suất % là heuristic từ confidence. **Worker** sau đó còn nhiều lớp (gates, risk) mà Dashboard không mô phỏng ở đây.
- **Phân tích AI** (tự động mỗi 15 phút hoặc thủ công trong Thao tác nâng cao): AI đọc **nến 1h/5m, giá, volume** và đưa ra góc nhìn **cấu trúc** — support/resistance, tích lũy, "vùng dễ fake", entry đẹp hay không. Có thể **trái với rule** khi AI thấy "không phải entry đẹp" dù rule bật tín hiệu.
- **Không có "một lệnh đúng" tuyệt đối.** Rule cho tính nhất quán và backtest; AI cho bối cảnh và lọc entry kém. **Khi hai bên trái ngược:** nên thận trọng — giảm size, chờ xác nhận thêm, hoặc bỏ qua; ưu tiên cảnh báo "vùng dễ fake" thường an toàn hơn.
        """)
    if signals_now:
        for s in signals_now:
            try:
                a = build_entry_analysis_from_dict(s)
                side_label = "LONG" if a.side == "long" else "SHORT"
                with st.expander(f"Ứng viên {side_label} — {a.symbol} ({a.strategy}) [chưa duyệt Worker]", expanded=True):
                    st.markdown(f"**Nếu giá lên/xuống:**")
                    st.code(f"{a.entry_zone_low} – {a.entry_zone_high}\n→ {a.side} tốt")
                    st.markdown("**Xác suất hiện tại:**")
                    st.markdown(f"- {a.prob_tp_pct}% hướng TP ({a.take_profit})")
                    st.markdown(f"- {a.prob_sideway_pct}% sideway")
                    st.markdown(f"- {a.prob_sl_pct}% chạm SL ({a.stop_loss})")
                    st.markdown(f"**Tỷ lệ R:** {a.r_multiple}R | **Lý do:** {a.rationale}")
            except Exception as e:
                st.warning(f"Không tạo được phân tích cho {s.get('symbol')}: {e}")
    else:
        st.info("Không có ứng viên strategy. Khi có, đây hiển thị vùng/R heuristic; Worker vẫn có thể từ chối.")

    # ---- Bảng ứng viên (raw) ----
    st.subheader("Bảng ứng viên strategy (theo thời gian thực)")
    _live_on_effective = get_effective_enable_live_binance_futures() and bool((getattr(settings, "binance_api_key", None) or "").strip() and (getattr(settings, "binance_api_secret", None) or "").strip())
    st.caption(
        f"Displayed candidates are filtered by **active runtime strategy scope** (now: `{_scope_txt}`), aligned with Worker `single_strategy_mode`."
    )
    st.info(
        "Cột **klines_1h_bars**: số nến 1h đưa vào `evaluate` (25 nếu API OK). Nếu **0**, rationale có thể là fallback giống Worker khi thiếu dữ liệu. "
        "Mở lệnh thật chỉ khi **Worker** pass risk/volatility/gates. "
        + ("Binance thật: Worker đặt lệnh khi duyệt xong." if _live_on_effective else "")
    )
    if signals_now:
        sig_df = pd.DataFrame(signals_now)
        st.dataframe(sig_df, width="stretch")
        st.caption(
            "Mỗi hàng = một (symbol, strategy) fire trong **scope runtime**. "
            + ("MR-only: tối đa một dòng mean_reversion/symbol khi evaluate fire." if _runtime_single_strategy else "Nhiều strategy: cùng symbol có thể nhiều hàng.")
        )
    else:
        st.caption("Không có ứng viên. Kiểm tra regime / điều kiện chiến lược.")

    # ---- Thao tác thủ công (nâng cao): Reset Cash, Chạy cycle ngay + Phân tích tình huống AI ----
    with st.expander("Thao tác thủ công (nâng cao)", expanded=False):
        st.markdown("**Reset số dư có thể đánh (Cash)** — đặt lại Cash của portfolio về số USD bạn nhập (dùng khi Cash âm hoặc muốn bắt đầu lại).")
        reset_cash_val = st.number_input("Số USD đặt làm Cash (số dư có thể cược)", min_value=0.0, value=300.0, step=50.0, key="reset_cash_input")
        if st.button("Reset Cash về số trên", key="reset_cash_btn"):
            try:
                portfolio = db.scalar(select(Portfolio).where(Portfolio.name == "Paper Portfolio"))
                if portfolio:
                    portfolio.cash_usd = float(reset_cash_val)
                    db.commit()
                    st.success(f"Đã đặt Cash = {reset_cash_val} USD. Trang sẽ tải lại.")
                else:
                    st.warning("Không tìm thấy portfolio 'Paper Portfolio'.")
                st.rerun()
            except Exception as e:
                st.error(f"Lỗi: {e}")
                db.rollback()
        st.divider()
        st.markdown("**Chạy cycle ngay** — ép chạy một lần cycle (mở lệnh nếu có tín hiệu). Bình thường Worker tự chạy mỗi vài giây.")
        if st.button("Chạy cycle ngay", type="secondary", key="run_cycle_now"):
            try:
                cycle = SimulationCycle()
                result = cycle.run(db, "Paper Portfolio", active_watchlist)
                db.commit()
                opened = result.get("opened", 0)
                if opened:
                    st.success(f"Đã mở {opened} lệnh. Trang sẽ tải lại.")
                else:
                    st.warning(
                        "Cycle chạy xong nhưng không mở lệnh mới (có thể do risk từ chối, đã đủ slot, hoặc điều kiện thay đổi khi Worker lấy giá)."
                    )
                st.rerun()
            except Exception as e:
                st.error(f"Lỗi khi chạy cycle: {e}")
                db.rollback()
        st.divider()
        st.markdown("**Phân tích tình huống (AI)** — gọi AI cho một symbol (nến 1h/5m, vị thế). Bình thường Worker tự chạy mỗi 15 phút cho symbol có vị thế.")
        situation_symbol = st.selectbox(
            "Symbol cần phân tích",
            options=get_watchlist() or ["SIREN", "BTC", "ETH"],
            key="situation_symbol",
        )
        situation_notes = st.text_area(
            "Ghi chú thêm (tùy chọn)",
            value="",
            height=60,
            key="situation_notes",
            placeholder="Ví dụ: Cấu trúc LH/LL. Support 0.50, 0.48.",
        )
        if st.button("Phân tích tình huống", key="run_situation"):
            with st.spinner("Đang lấy nến 1h và gọi AI..."):
                try:
                    klines = get_klines_1h(situation_symbol, limit=5)
                    try:
                        klines_5m = get_klines_5m(situation_symbol, limit=12)
                    except Exception:
                        klines_5m = []
                    q = get_quotes_with_fallback([situation_symbol])
                    quote = q.get(situation_symbol)
                    if not quote:
                        st.warning(f"Không lấy được giá cho {situation_symbol}. Thử lại hoặc kiểm tra nguồn giá.")
                    else:
                        pos_for_symbol = [
                            {"side": p.side, "entry_price": p.entry_price, "stop_loss": p.stop_loss, "take_profit": p.take_profit, "strategy_name": p.strategy_name}
                            for p in open_positions if p.symbol == situation_symbol
                        ]
                        ins_for_symbol = next((i for i in system_insights if i["symbol"] == situation_symbol), None)
                        extra_notes_for_ai = situation_notes.strip()
                        if ins_for_symbol:
                            sys_context = (
                                f"Regime hiện tại: {ins_for_symbol.get('regime', '')} — {ins_for_symbol.get('regime_reason', '')}. "
                                f"Đường giá: {ins_for_symbol.get('price_state', '')}. "
                                f"Dấu hiệu vào lệnh (rule): {ins_for_symbol.get('entry_signals', '')}"
                            )
                            extra_notes_for_ai = f"{sys_context}\n\n{extra_notes_for_ai}" if extra_notes_for_ai else sys_context
                        signal_for_symbol = next((s for s in signals_now if s.get("symbol") == situation_symbol), None)
                        if signal_for_symbol:
                            try:
                                a = build_entry_analysis_from_dict(signal_for_symbol)
                                side_lbl = "LONG" if a.side == "long" else "SHORT"
                                signal_context = (
                                    f"Hệ thống rule đang báo: **{side_lbl} tốt** — vùng vào {a.entry_zone_low} – {a.entry_zone_high}, "
                                    f"TP={a.take_profit}, SL={a.stop_loss}, tỷ lệ R={a.r_multiple}R, lý do: {a.rationale}. "
                                    f"Bạn hãy đánh giá: trong bối cảnh cấu trúc/nến hiện tại, entry này có phải 'entry đẹp' hay dễ fake? Trả lời rõ đồng ý hoặc không đồng ý và lý do."
                                )
                                extra_notes_for_ai = f"{extra_notes_for_ai}\n\n{signal_context}" if extra_notes_for_ai else signal_context
                            except Exception:
                                pass
                        from core.reflection.ai_situation import analyze_market_situation
                        result = analyze_market_situation(
                            symbol=situation_symbol,
                            klines_1h=klines,
                            quote_price=quote.price,
                            quote_pct_24h=quote.percent_change_24h,
                            quote_volume_24h=quote.volume_24h,
                            positions_for_symbol=pos_for_symbol,
                            extra_notes=extra_notes_for_ai,
                            klines_5m=klines_5m,
                            reason="manual_dashboard",
                        )
                        if result:
                            if result.startswith("ERROR: "):
                                st.error("Lỗi gọi API OpenAI: " + result[7:])
                            else:
                                st.markdown("---")
                                st.markdown("### Kết quả phân tích")
                                st.markdown(result)
                        else:
                            st.info("Chưa cấu hình OPENAI_API_KEY trong .env hoặc key rỗng.")
                except Exception as e:
                    st.error(f"Lỗi: {e}")

    # ---- Open Positions (giá hiện tại, lời/lỗ tại thời điểm hiện tại, nút đóng lệnh) ----
    st.subheader("Lệnh đang mở")
    _live_on = get_effective_enable_live_binance_futures()
    _has_binance_creds = bool((getattr(settings, "binance_api_key", None) or "").strip() and (getattr(settings, "binance_api_secret", None) or "").strip())
    _lev = max(1, min(125, getattr(settings, "binance_futures_leverage", 20)))
    st.caption(
        "Lời/lỗ theo giá từ nguồn đang dùng (CMC hoặc Binance). Dùng **Đóng lệnh ngay** để chốt theo giá hiện tại. "
        "SL/TP được kiểm tra mỗi lần mở/refresh Dashboard và mỗi chu kỳ Worker — lệnh chạm SL hoặc TP sẽ tự đóng."
        + (f" Khi bật đánh thật Binance Futures: đòn bẩy **{_lev}x** (chỉnh `BINANCE_FUTURES_LEVERAGE` trong .env)." if _live_on else "")
    )
    if _live_on and _has_binance_creds:
        st.caption("Danh sách lấy từ **DB**. **Đồng bộ từ Binance**: đóng trong DB những vị thế không còn trên sàn; thêm vào DB những vị thế đang có trên sàn; cập nhật TP/SL từ sàn vào DB.")
        if st.button("Đồng bộ từ Binance", key="sync_binance_positions"):
            try:
                exec_backend = get_execution_backend()
                if not hasattr(exec_backend, "get_binance_open_positions"):
                    st.info("Chỉ áp dụng khi backend là Binance Futures.")
                else:
                    binance_list = exec_backend.get_binance_open_positions()
                    binance_set = {(b["symbol"], b["position_side"]) for b in binance_list}
                    hedge = getattr(exec_backend, "_hedge_mode", None)
                    if hedge is None and hasattr(exec_backend, "_signed_request"):
                        from core.execution.binance_futures import _is_hedge_mode
                        hedge = _is_hedge_mode(exec_backend)
                    portfolio = db.scalar(select(Portfolio).where(Portfolio.name == "Paper Portfolio"))
                    closed_count = 0
                    for p in open_positions:
                        ps = ("LONG" if p.side == "long" else "SHORT") if hedge else "BOTH"
                        if (p.symbol, ps) not in binance_set:
                            p.is_open = False
                            if getattr(p, "closed_at", None) is None:
                                p.closed_at = datetime.utcnow()
                            _open_d = db.scalar(
                                select(Trade)
                                .where(Trade.position_id == p.id, Trade.action == "open")
                                .order_by(Trade.id.asc())
                            )
                            _ct_d = Trade(
                                portfolio_id=p.portfolio_id,
                                position_id=p.id,
                                symbol=p.symbol,
                                side=p.side,
                                strategy_name=p.strategy_name or "",
                                action="close",
                                price=p.entry_price,
                                quantity=p.quantity,
                                fee_usd=0.0,
                                pnl_usd=0.0,
                                note="Đồng bộ từ Binance: không còn vị thế trên sàn",
                                capital_bucket=normalize_bucket(getattr(p, "capital_bucket", None)),
                            )
                            copy_execution_kpi_open_to_close(_ct_d, _open_d)
                            db.add(_ct_d)
                            closed_count += 1
                    db.flush()
                    added_count = 0
                    still_open_set = {(p.symbol, ("LONG" if p.side == "long" else "SHORT") if hedge else "BOTH") for p in open_positions if p.is_open}
                    added_positions = []
                    for b in binance_list:
                        if (b["symbol"], b["position_side"]) in still_open_set:
                            continue
                        if not portfolio:
                            break
                        side = b.get("side", "long" if b["position_side"] == "LONG" else "short")
                        pos = Position(
                            portfolio_id=portfolio.id,
                            symbol=b["symbol"],
                            side=side,
                            strategy_name="Đồng bộ Binance",
                            entry_price=b["entry_price"],
                            quantity=b["quantity"],
                            stop_loss=None,
                            take_profit=None,
                            confidence=0.0,
                            opened_at=datetime.utcnow(),
                            is_open=True,
                            capital_bucket="core",
                        )
                        db.add(pos)
                        db.flush()
                        db.add(Trade(
                            portfolio_id=portfolio.id,
                            position_id=pos.id,
                            symbol=pos.symbol,
                            side=pos.side,
                            strategy_name=pos.strategy_name or "",
                            action="open",
                            price=pos.entry_price,
                            quantity=pos.quantity,
                            fee_usd=0.0,
                            pnl_usd=0.0,
                            note="Đồng bộ từ Binance: thêm vị thế từ sàn",
                            capital_bucket="core",
                        ))
                        added_count += 1
                        added_positions.append(pos)
                        still_open_set.add((b["symbol"], b["position_side"]))
                    all_open_now = [p for p in open_positions if p.is_open] + added_positions
                    updated_sl_tp = 0
                    if hasattr(exec_backend, "get_current_sl_tp_from_binance"):
                        from core.execution.simulator import PaperExecutionSimulator
                        sim = PaperExecutionSimulator()
                        for p in all_open_now:
                            ps = ("LONG" if p.side == "long" else "SHORT") if hedge else "BOTH"
                            if (p.symbol, ps) not in binance_set:
                                continue
                            sl_b, tp_b = exec_backend.get_current_sl_tp_from_binance(p.symbol, ps)
                            if (sl_b is not None and sl_b != p.stop_loss) or (tp_b is not None and tp_b != p.take_profit):
                                sim.update_position_sl_tp(db, p, sl_b, tp_b, "Cập nhật TP/SL từ Binance")
                                updated_sl_tp += 1
                    db.commit()
                    msg = f"Đã đồng bộ: {closed_count} lệnh đóng (không còn trên sàn), {added_count} vị thế thêm từ sàn, {updated_sl_tp} cập nhật TP/SL từ sàn."
                    st.success(msg)
            except Exception as e:
                st.error(f"Lỗi đồng bộ: {e}")
                db.rollback()
                import traceback
                st.code(traceback.format_exc())
            st.rerun()
    if open_positions:
        executor = get_execution_backend()
        for p in open_positions:
            price_now = quotes_now.get(p.symbol)
            direction = 1 if p.side == "long" else -1
            unrealized_usd = (price_now.price - p.entry_price) * p.quantity * direction if price_now else None
            with st.container():
                c1, c2, c3, c4, c5 = st.columns([2, 1, 1, 1.5, 1])
                with c1:
                    st.markdown(f"**{p.symbol}** · {p.side} · {p.strategy_name}")
                    sl_str = f"{p.stop_loss:.4f}" if p.stop_loss is not None else "—"
                    tp_str = f"{p.take_profit:.4f}" if p.take_profit is not None else "—"
                    st.caption(f"Vào {p.entry_price:.4f} · SL {sl_str} · TP {tp_str}")
                with c2:
                    st.metric("Khối lượng", f"{p.quantity:.6f}")
                with c3:
                    st.metric("Giá hiện tại", f"{price_now.price:.4f}" if price_now else "—")
                with c4:
                    if unrealized_usd is not None:
                        st.metric("Lời/lỗ hiện tại (USD)", f"{unrealized_usd:,.2f}")
                    else:
                        st.metric("Lời/lỗ hiện tại (USD)", "—")
                with c5:
                    can_close = price_now is not None
                    if st.button("Đóng lệnh ngay", key=f"close_{p.id}", type="primary", disabled=not can_close):
                        try:
                            exit_price = price_now.price
                            executor.close_position(db, p, exit_price, note="Đóng thủ công từ dashboard")
                            db.commit()
                            st.success(f"Đã đóng lệnh {p.symbol} tại giá {exit_price:.4f}.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Lỗi khi đóng lệnh: {e}")
                            db.rollback()
                    if not can_close:
                        st.caption("Chưa có giá")
                st.divider()
        # Bảng tổng hợp (giữ để xem nhanh)
        rows = []
        for p in open_positions:
            r = {
                "symbol": p.symbol,
                "side": p.side,
                "entry": p.entry_price,
                "qty": p.quantity,
                "current_price": None,
                "Lời/lỗ chưa chốt (USD)": None,
            }
            if p.symbol in quotes_now:
                price_now = quotes_now[p.symbol].price
                direction = 1 if p.side == "long" else -1
                u = (price_now - p.entry_price) * p.quantity * direction
                r["current_price"] = round(price_now, 4)
                r["Lời/lỗ chưa chốt (USD)"] = round(u, 2)
            rows.append(r)
        with st.expander("Bảng tổng hợp lệnh đang mở"):
            st.dataframe(pd.DataFrame(rows), width="stretch")
    else:
        st.info("Không có lệnh đang mở.")

    # ---- Recent Trades ----
    st.subheader("Recent Trades")
    pos_entry = {p.id: p.entry_price for p in positions}
    trade_rows = []
    for t in trades[-50:]:
        if t.action == "open":
            gia_vao_str = f"{t.price:.4f}"
            gia_dong_str = "—"
        else:
            entry = pos_entry.get(t.position_id) if t.position_id else None
            gia_vao_str = f"{entry:.4f}" if entry is not None else "—"
            gia_dong_str = f"{t.price:.4f}"
        trade_rows.append({
            "symbol": t.symbol,
            "action": t.action,
            "side": t.side,
            "strategy": t.strategy_name,
            "Giá vào": gia_vao_str,
            "Giá đóng": gia_dong_str,
            "Lời/lỗ (USD)": t.pnl_usd,
            "time": t.created_at,
        })
    trade_df = pd.DataFrame(trade_rows)
    st.dataframe(trade_df, width="stretch")
    st.caption("Giá vào = giá lúc mở lệnh, Giá đóng = giá lúc đóng. Lời/lỗ (USD) chỉ có khi đóng lệnh (sau phí).")

    # ---- Post-Trade Review (v4: vì sao vào / vì sao thua) ----
    closed_journals = sorted(
        [j for j in journals if j.result_summary],
        key=lambda x: x.id,
        reverse=True,
    )[:10]
    if closed_journals:
        try:
            from core.journal.context_builder import deserialize_reasons, deserialize_mistake_tags
        except ImportError:
            deserialize_reasons = lambda x: []
            deserialize_mistake_tags = lambda x: []
        st.subheader("Post-Trade Review (10 lệnh gần nhất)")
        st.caption("Vì sao vào lệnh (reasons, regime, confidence) và vì sao thua (exit_reason, mistake_tags).")
        review_rows = []
        for j in closed_journals:
            reasons = deserialize_reasons(j.reasons)
            tags = deserialize_mistake_tags(j.mistake_tags)
            review_rows.append({
                "symbol": j.symbol,
                "side": j.side or "—",
                "strategy": j.strategy_name,
                "vì sao vào": ((reasons[0][:50] + "…") if len(reasons[0]) > 50 else reasons[0]) if reasons else ((j.entry_reason[:50] + "…") if (j.entry_reason and len(j.entry_reason) > 50) else (j.entry_reason or "—")),
                "TP/SL lý do": (j.tp_sl_explanation[:80] + "…") if getattr(j, "tp_sl_explanation", None) and len(j.tp_sl_explanation) > 80 else (getattr(j, "tp_sl_explanation", None) or "—"),
                "regime": j.regime,
                "confidence": f"{(j.setup_score or 0)/100:.0%}" if j.setup_score else "—",
                "exit": j.exit_reason or "—",
                "mistake_tags": ", ".join(tags) if tags else "—",
                "R": f"{j.result_r:.2f}" if j.result_r is not None else "—",
                "PnL (summary)": (j.result_summary or "")[:60] + ("…" if (j.result_summary and len(j.result_summary) > 60) else ""),
            })
        st.dataframe(pd.DataFrame(review_rows), width="stretch")
    else:
        st.caption("Chưa có lệnh đóng có journal (Post-Trade Review sẽ có sau khi có lệnh đóng).")

    # ---- Trạng thái kinh nghiệm & học tập của AI ----
    st.subheader("Trạng thái kinh nghiệm & học tập")
    st.caption("Số liệu học được từ lệnh đã đóng, hiệu quả từng chiến lược, lỗi lặp lại, phản tư AI và khuyến nghị.")
    today = pd.Timestamp.utcnow().date()
    portfolio = next((p for p in portfolios if p.name == "Paper Portfolio"), None)
    portfolio_id = portfolio.id if portfolio else None
    reflection = ReflectionEngine().build_daily_reflection(db, today, portfolio_id=portfolio_id)
    recs = RecommendationEngine().next_steps(reflection, open_count)
    m = reflection.get("metrics") or {}

    with st.expander("Số liệu kinh nghiệm (từ lệnh đã đóng)", expanded=True):
        _ar = f"{m.get('avg_r_multiple', 0):.2f}" if m.get("avg_r_trusted") else "— (chưa có R hợp lệ)"
        st.markdown(
            f"**Tổng lệnh đã đóng:** {m.get('total_trades', 0)} | **Win rate:** {m.get('win_rate', 0)*100:.1f}% | "
            f"**Profit factor:** {m.get('profit_factor', 0):.2f} | **Avg R (trusted):** {_ar} | **Sharpe (sim):** {m.get('sharpe_simulated', 0):.2f}"
        )
        acc = m.get("strategy_accuracy") or {}
        if acc:
            st.markdown("**Hiệu quả từng chiến lược (học từ dữ liệu):**")
            for strat, v in acc.items():
                if isinstance(v, dict):
                    wr = v.get("win_rate", 0) * 100
                    n = v.get("trades", 0)
                    st.markdown(f"- **{strat}**: {wr:.0f}% thắng ({v.get('wins', 0)}/{n} lệnh)")
    tp_reach = reflection.get("tp_reach_analysis") or {}
    with st.expander("TP không đạt — phân tích nguyên nhân (long đóng lãi nhưng không chạm TP)", expanded=bool(tp_reach.get("count"))):
        st.caption("Lệnh long đóng có lãi chủ yếu do SL được kéo lên (bảo vệ lời), không có lệnh đạt TP. Nguyên nhân: TP quá cao hay thiếu thời gian?")
        if tp_reach.get("count", 0) > 0:
            st.markdown(f"**Số lệnh long đóng có lãi (không phải TP):** {tp_reach['count']} | **Thời gian giữ TB:** {tp_reach.get('avg_hold_min')} phút | **TP tại entry TB:** {tp_reach.get('avg_tp_pct')}% | **Lời thực tế TB:** {tp_reach.get('avg_actual_pct')}%")
            if tp_reach.get("diagnosis"):
                st.markdown("**Chẩn đoán (rule-based):** " + tp_reach["diagnosis"])
            if tp_reach.get("suggestion"):
                st.markdown("**Gợi ý:** " + tp_reach["suggestion"])
            if tp_reach.get("ai_diagnosis"):
                st.markdown("**Phân tích chuyên gia (AI):**")
                st.markdown(tp_reach["ai_diagnosis"])
        else:
            st.caption("Chưa có đủ dữ liệu (hoặc chưa có long đóng có lãi mà không phải TP trong 30 ngày).")

    profit_source = reflection.get("profit_by_exit_reason") or {}
    with st.expander("Nguồn lợi nhuận (cắt lãi / ăn non / chiến thuật đúng)", expanded=bool(profit_source.get("by_exit_reason"))):
        st.caption("Lợi nhuận 30 ngày gần: từ Chốt lãi (TP), Cắt lỗ (SL), Đóng chủ động, Đồng bộ Binance, Thủ công.")
        if profit_source.get("summary_text"):
            st.markdown(profit_source["summary_text"])
        by_reason = profit_source.get("by_exit_reason") or {}
        if by_reason:
            total = profit_source.get("total_pnl_usd") or 0
            labels = {"tp_hit": "Chốt lãi (TP)", "sl_hit": "Cắt lỗ (SL)", "proactive": "Đóng chủ động", "sync_binance": "Đồng bộ Binance", "manual": "Thủ công", "unknown": "Không rõ"}
            for reason in ["tp_hit", "proactive", "sync_binance", "manual", "sl_hit", "unknown"]:
                if reason not in by_reason:
                    continue
                d = by_reason[reason]
                pct = (d["pnl_usd"] / total * 100) if total != 0 else 0
                st.caption(f"**{labels.get(reason, reason)}**: {d['pnl_usd']:+.2f} USD — {pct:.0f}% tổng PnL | {d['count']} lệnh, {d['count_win']} thắng")
        elif not profit_source.get("summary_text"):
            st.caption("Chưa có lệnh đóng trong 30 ngày.")
    with st.expander("v5: Số lệnh theo strategy & regime (mục tiêu 50–100)", expanded=False):
        closed_j = [j for j in journals if j.result_summary]
        by_strategy = {}
        by_regime_total = {}
        by_regime_loss = {}
        for j in closed_j:
            by_strategy[j.strategy_name] = by_strategy.get(j.strategy_name, 0) + 1
            reg = j.regime or "unknown"
            by_regime_total[reg] = by_regime_total.get(reg, 0) + 1
            if j.result_r is not None and j.result_r < 0:
                by_regime_loss[reg] = by_regime_loss.get(reg, 0) + 1
        st.markdown("**Số lệnh đã đóng theo strategy (v5: nên đạt 50–100 trước khi thêm strategy):**")
        for strat, count in sorted(by_strategy.items(), key=lambda x: -x[1]):
            need = "OK" if count >= 50 else f"can {50 - count} nua"
            st.markdown(f"- **{strat}**: {count} lenh — {need}")
        st.markdown("**Regime (số lệnh / số lỗ — biết regime nào lỗ):**")
        for reg in sorted(by_regime_total.keys(), key=lambda r: -by_regime_total[r]):
            total = by_regime_total[reg]
            loss = by_regime_loss.get(reg, 0)
            wr = ((total - loss) / total * 100) if total else 0
            st.markdown(f"- **{reg}**: {total} lenh, {loss} thua (winrate {wr:.0f}%)")
        if not closed_j:
            st.caption("Chua co lenh dong co journal.")

    with st.expander("Lỗi lặp lại & pattern (học từ journal)", expanded=True):
        if reflection.get("repeated_mistakes"):
            st.markdown("**Lỗi lặp lại (cần tránh):**")
            for x in reflection["repeated_mistakes"]:
                st.write(f"- {x['count']}x {x['text']}")
        else:
            st.caption("Chưa có lỗi lặp được ghi nhận.")
        top = reflection.get("top_pattern", "—")
        st.markdown(f"**Chiến lược xuất hiện nhiều nhất trong journal:** {top}")

    learned = reflection.get("learned_from_history") or {}
    warnings = learned.get("warnings") or []
    with st.expander("Hệ thống tự nhận ra (đọc lịch sử 30 ngày)", expanded=bool(warnings)):
        st.caption("Từ dữ liệu lệnh đóng + journal mistakes: combo strategy+symbol thua nhiều hoặc SL kích hoạt quá nhanh.")
        if warnings:
            for w in warnings:
                st.markdown(f"- **{w.get('type', '')}:** {w.get('message', '')}")
        else:
            st.caption("Chưa đủ dữ liệu hoặc chưa có cảnh báo (cần ≥2 lệnh đóng theo từng nhóm strategy+symbol).")

    with st.expander("Phản tư AI (khi có OPENAI_API_KEY)", expanded=bool(reflection.get("ai_summary"))):
        if reflection.get("ai_summary"):
            st.markdown("**Phản tư ngày:**")
            st.markdown(reflection["ai_summary"])
        if reflection.get("ai_next_day_plan"):
            st.markdown("**Kế hoạch ngày mai:**")
            st.markdown(reflection["ai_next_day_plan"])
        suggested = reflection.get("suggested_actions") or []
        if suggested:
            st.markdown("**Hành động đề xuất (v4):**")
            for a in suggested:
                st.write(f"- `{a.get('type', '')}`: {a.get('strategy', '')} {a.get('regime', '')} {a.get('value', '')}".strip())
        if not reflection.get("ai_summary") and not reflection.get("ai_next_day_plan") and not suggested:
            key_status = (settings.openai_api_key or "").strip()
            if key_status:
                st.caption("Key đã cấu hình nhưng AI chưa phản hồi. Kiểm tra key hợp lệ (một dòng, không dán hai lần). Nếu key bị dán trùng, app sẽ tự lấy key đầu.")
            else:
                st.caption("Chưa có phản tư AI. Thêm OPENAI_API_KEY trong .env (một key, không dán trùng).")

    with st.expander("Strategy Health (v4)", expanded=False):
        acc = m.get("strategy_accuracy") or {}
        if acc:
            for strat, v in acc.items():
                if isinstance(v, dict):
                    wr = v.get("win_rate", 0) * 100
                    n = v.get("trades", 0)
                    st.markdown(f"- **{strat}**: winrate {wr:.0f}% ({v.get('wins', 0)}/{n} lệnh)")
        else:
            st.caption("Chưa đủ dữ liệu theo strategy.")

    with st.expander("Candidate Config (v4)", expanded=False):
        try:
            from core.ai.optimizer_agent import get_candidate_strategy_config
            cand = get_candidate_strategy_config()
            if cand:
                st.json(cand)
                st.caption("Chạy: python scripts/run_backtest.py → python scripts/promote_candidate.py để so sánh và promote.")
            else:
                st.caption("Chưa có strategy.candidate.json. Chạy reflection rồi: python scripts/run_reflection.py --apply-candidate")
        except Exception as e:
            st.caption(f"Không đọc được candidate: {e}")

    with st.expander("Blocked Trades (lệnh bị risk chặn)", expanded=False):
        try:
            from core.rejected_signals_log import get_rejected_signals
            blocked = get_rejected_signals(limit=30)
            if blocked:
                st.dataframe(pd.DataFrame(blocked), width="stretch")
            else:
                st.caption("Chưa có lệnh nào bị chặn trong phiên gần đây.")
        except Exception as e:
            st.caption(f"Không đọc được log: {e}")

    # ---- Profit Layer v6 ----
    st.subheader("Profit Layer (v6)")
    st.caption("Sizing động (confidence × regime × strategy weight × allocation), volatility guard, expectancy.")
    try:
        from core.profit.profit_config_resolve import load_profit_config_resolved as _load_resolved
        from core.profit.strategy_weight_engine import compute_strategy_weights
        from core.profit.expectancy_engine import compute_expectancy_map
        profit_cfg = _load_resolved()
        with st.expander("Profit Layer Decision (công thức & config)", expanded=False):
            st.markdown("**Công thức size:** `base_size × confidence_mult × regime_score × strategy_weight × portfolio_heat_mult`; volatility guard block/reduce trước risk.")
            st.caption(
                "**Regime multiplier** trên bảng ứng viên = `get_regime_score(regime, profit_cfg, strategy_name=…)` "
                "từ `profit.active.json` (đã merge profile MR + overlay): "
                "ưu tiên `sizing.regime_scores_by_strategy.<strategy>.<regime>`, "
                "không có thì `sizing.regime_scores` merge default (risk_off **0.55**, không còn legacy 0.4 khi `regime_scores` rỗng). "
                "`regime_strategy.v1.json` chỉ thứ tự strategy theo regime — **không** chứa điểm regime sizing."
            )
            if profit_cfg.get("sizing"):
                st.json(profit_cfg["sizing"])
            if profit_cfg.get("volatility_guard"):
                st.markdown("**Volatility guard:**")
                st.json(profit_cfg["volatility_guard"])
        with st.expander("Strategy Allocation Table (weight theo PF/win rate)", expanded=True):
            sw = compute_strategy_weights(db, portfolio_id=portfolio_id, lookback_days=30, min_sample=5)
            if sw:
                rows = [{"strategy": s, "weight": w} for s, w in sorted(sw.items(), key=lambda x: -x[1])]
                st.dataframe(pd.DataFrame(rows), width="stretch")
            else:
                st.caption("Chưa đủ lệnh đóng (cần ≥5 lệnh/strategy trong 30 ngày).")
        with st.expander("Volatility Guard", expanded=False):
            st.caption("Block/reduce khi ATR/price hoặc |change_24h| vượt ngưỡng. Lệnh bị chặn có reason chứa 'volatility_guard' trong Blocked Trades.")
            if profit_cfg.get("volatility_guard"):
                st.json(profit_cfg["volatility_guard"])
        with st.expander("Portfolio Heat & Allocation", expanded=False):
            open_pos = list(db.scalars(select(Position).where(Position.is_open == True, Position.portfolio_id == portfolio_id))) if portfolio_id else []
            st.markdown(f"**Vị thế đang mở:** {len(open_pos)}. Heat ≈ tổng R (mỗi lệnh ~1R). Mult giảm khi heat > max_portfolio_heat_r hoặc nhiều lệnh cùng strategy.")
            if profit_cfg.get("allocation"):
                st.json(profit_cfg["allocation"])
        with st.expander("Expectancy Map (R theo strategy × regime × side)", expanded=False):
            exp_map = compute_expectancy_map(db, portfolio_id=portfolio_id, last_n_days=90, min_sample=2)
            if exp_map:
                rows = []
                for (strat, reg, side), v in sorted(exp_map.items(), key=lambda x: -x[1].get("expectancy_r", 0)):
                    rows.append({"strategy": strat, "regime": reg, "side": side, "expectancy_r": v.get("expectancy_r"), "sample": v.get("sample"), "win_rate": v.get("win_rate")})
                st.dataframe(pd.DataFrame(rows), width="stretch")
            else:
                st.caption("Chưa đủ mẫu (≥2 lệnh theo từng combo strategy/regime/side trong 90 ngày).")
    except Exception as e:
        st.caption(f"Profit layer: {e}")

    with st.expander("Regime Map (v4)", expanded=False):
        if quotes_now and active_watchlist:
            sym = active_watchlist[0] if active_watchlist else None
            if sym and sym in quotes_now:
                q = quotes_now[sym]
                reg = derive_regime(q.percent_change_24h, q.volume_24h)
                st.markdown(f"**Regime hiện tại ({sym}):** {reg}")
                if reg == "high_momentum":
                    st.caption("Strategy phù hợp: trend_following, breakout_momentum, liquidity_sweep_reversal (short).")
                elif reg == "risk_off":
                    st.caption("Strategy phù hợp: mean_reversion (long). Tránh momentum.")
                else:
                    st.caption("Regime balanced — chọn strategy theo điều kiện cụ thể.")
            else:
                st.caption("Chưa có giá cho symbol đầu watchlist.")
        else:
            st.caption("Chưa có active watchlist hoặc giá.")

    st.markdown("**Khuyến nghị (từ rule + dữ liệu + AI):**")
    for item in recs:
        st.write(f"- {item}")

    # ---- Daily Reports ----
    st.subheader("Daily Reports")
    for report in reports[:5]:
        with st.expander(f"{report.report_date} - {report.headline}"):
            st.markdown(report.summary_markdown)
            st.markdown(report.recommendations_markdown)

    # ---- Equity chart ----
    st.subheader("Equity Snapshots")
    snap_df = pd.DataFrame([
        {"date": s.snapshot_date, "equity_usd": s.equity_usd, "realized_pnl_usd": s.realized_pnl_usd}
        for s in snapshots[:30]
    ])
    if not snap_df.empty:
        st.line_chart(snap_df.set_index("date")[["equity_usd", "realized_pnl_usd"]])
    else:
        st.caption("Chưa có snapshot.")

if auto_refresh > 0:
    import time
    st.caption(f"Tự động refresh sau {auto_refresh} giây...")
    time.sleep(auto_refresh)
    st.rerun()






