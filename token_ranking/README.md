# Token Opportunity Ranking Engine

Hệ thống danh sách token có khả năng **sắp có dấu hiệu vào lệnh cao nhất** theo từng loại / từng chiến thuật. Chỉ quét symbol **Binance** (Futures USDT mặc định), chấm điểm Trendability / Tradeability / Setup Readiness và xây các watchlist theo strategy.

**Repo GitHub (clone độc lập):** [github.com/huyvq8/tokenranking26](https://github.com/huyvq8/tokenranking26)

Nếu bạn phát triển trong monorepo `TradeAuto`, sau khi sửa `token_ranking/` có thể đẩy lên repo trên bằng (từ thư mục gốc `TradeAuto`):

```powershell
git subtree push --prefix=token_ranking tokenranking main
```

*(Remote `tokenranking` trỏ tới URL trên; thêm một lần: `git remote add tokenranking https://github.com/huyvq8/tokenranking26.git`.)*

## Chạy

- **Port mặc định:** 8502 (chạy tách biệt dashboard chính).

**Lưu ý đường dẫn `requirements.txt`:**

| Bạn đang đứng ở thư mục | Lệnh cài đặt |
|-------------------------|--------------|
| `E:\TradeAuto` | `pip install -r token_ranking/requirements.txt` |
| `E:\TradeAuto\token_ranking` | `pip install -r requirements.txt` *(không dùng `token_ranking/requirements.txt`)* |

Từ thư mục **TradeAuto** (PowerShell):

```powershell
pip install -r token_ranking/requirements.txt
$env:PYTHONPATH = "e:\TradeAuto\token_ranking"
python token_ranking/app.py
```

Hoặc từ thư mục **token_ranking** (double-click `run.bat` hoặc):

```powershell
pip install -r requirements.txt
$env:PYTHONPATH = "."
python app.py
```

Sau đó mở: **http://localhost:8502** (hoặc `http://localhost:<port>` nếu đổi port).

### Port 8502 bị chiếm (WinError 10048)

Một bản **Token Ranking** (hoặc app khác) đã đang chạy trên 8502.

**Cách 1 — Tắt process cũ (CMD):**
```bat
netstat -ano | findstr :8502
taskkill /PID <so_pid> /F
```

**Cách 2 — Đổi port tạm thời:**
```bat
set TOKEN_RANKING_PORT=8503
python app.py
```
Mở **http://localhost:8503**

**Cách 3 — Sửa vĩnh viễn:** `config/opportunity_engine.v1.json` → `"server_port": 8503`

## API

| Endpoint | Mô tả |
|----------|--------|
| `GET /` | Dashboard giao diện web |
| `GET /api/health` | Health check |
| `GET /api/refresh` hoặc `POST /api/refresh` | Làm mới dữ liệu (load lại universe + score + watchlist) |
| `GET /api/rankings` | Top 100 token theo điểm tổng |
| `GET /api/watchlists` | Tất cả watchlist theo từng chiến thuật |
| `GET /api/watchlists/{list_type}` | Một watchlist: `trend_long`, `breakout`, `pullback`, `short`, `low_risk`, `high_liquidity` |
| `GET /api/candidates` | Ứng viên đã gộp (dedupe) cho tầng xử lý / Strategy Router |

## Đã bổ sung (theo spec engine)

- **OHLCV Binance Futures** lưu SQLite (`data/ranking.db`), fetch theo `primary_ohlcv_timeframe` (mặc định `1h`), tăng dần theo batch.
- **`min_ohlcv_bars`**: symbol không đủ nến trong DB sau fetch → **bỏ qua chấm điểm** (log `insufficient_ohlcv`).
- **`min_listing_days`**: với Futures có `onboardDate`; nếu **không có** ngày listing → **không loại** (phù hợp Spot).
- **Behavior profile** (`behavior_profiler.py`): persistence, false-break proxy, wick/body, v.v.
- **Regime chi tiết**: `squeeze`, `expansion`, `panic`, `high_volatility`, `uptrend`, `downtrend`, `range`, …
- **Token Intelligence nội bộ** (`intelligence_local.py`) + `config/token_classification.v1.json` + `config/strategy_routing.v1.json` (đồng bộ logic với Trading Lab Pro).
- **Penalty** manipulation theo `manipulation_risk` + optional CMC (`enable_cmc_enrich` + `CMC_API_KEY`).
- **Funding rate** Futures (`fetch_funding`) đưa vào DB/API.
- **Structured logs** (JSON dòng): `BINANCE_UNIVERSE_LOADED`, `UNIVERSE_FILTERED`, `OHLCV_PROFILE_BUILT`, `OPPORTUNITY_SCORED`, `TOKEN_PROFILE_BUILT`, `REGIME_PROFILE_BUILT`, `WATCHLIST_BUILT`, `CANDIDATE_SELECTED`.
- **Export file** `out/latest_candidates.json` sau mỗi lần chạy pipeline (refresh).
- **Bảng CSV** `out/watchlists_latest.csv` — mở bằng Excel; mỗi dòng = một token trong một watchlist (có `list_type`, `rank`, điểm, regime, loại token…). Ghi đè mỗi lần refresh.
- **Tests**: `pytest tests/` (hoặc `python -c` gọi hàm trong `tests/test_engine.py`).

## Tích hợp Trading Lab Pro

Worker / orchestrator có thể định kỳ gọi `GET http://localhost:8502/api/candidates` hoặc đọc file `out/latest_candidates.json` (cùng máy). Mỗi phần tử có `symbol`, `score`, `regime`, `source_lists`. Policy chi tiết (short/hedge/strategy) nằm trong `profile_json` từ `GET /api/rankings`.

## Cấu hình

File `config/opportunity_engine.v1.json`:

- `universe_mode`: `futures_only` | `spot_only` | `spot_and_futures`
- `min_avg_daily_volume_usd`, `min_listing_days`, `min_ohlcv_bars`
- `primary_ohlcv_timeframe`, `ohlcv_limit`, `ohlcv_fetch_mode`: `top_volume` | `all_filtered`, `max_symbols_for_ohlcv_scan`, `ohlcv_request_delay_sec`
- `fetch_funding`, `enable_cmc_enrich`, `db_path` (null = mặc định `data/ranking.db`)
- `export_candidates_path`, `export_watchlists_csv`, `max_export_candidates`
- `top_n_per_watchlist`, `scoring_weights`, `server_port`

## Watchlist theo chiến thuật

- **Trend Long** — token momentum tăng, regime high_momentum
- **Breakout** — tăng mạnh + volume (setup breakout)
- **Pullback** — balanced, giảm nhẹ (vùng pullback)
- **Short** — regime risk_off, giảm mạnh; **loại token `shortability=disabled`** (vd. meme)
- **Pullback** — **loại `meme`** (không khuyến nghị mean-reversion style)
- **Low Risk** — biến động thấp, thanh khoản ổn
- **High Liquidity** — xếp theo volume 24h

Tài liệu thiết kế: `token_opportunity_ranking_engine.md`.
