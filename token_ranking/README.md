# Token Opportunity Ranking Engine

Hệ thống danh sách token có khả năng **sắp có dấu hiệu vào lệnh cao nhất** theo từng loại / từng chiến thuật. Chỉ quét symbol **Binance** (Futures USDT mặc định), chấm điểm Trendability / Tradeability / Setup Readiness và xây các watchlist theo strategy.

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

## Cấu hình

File `config/opportunity_engine.v1.json`:

- `universe_mode`: `futures_only` | `spot_only` | `spot_and_futures`
- `min_avg_daily_volume_usd`: lọc symbol ít volume
- `top_n_per_watchlist`: số token tối đa mỗi danh sách
- `scoring_weights`: trọng số trendability / tradeability / setup_readiness
- `server_port`: port chạy app (mặc định 8502)

## Watchlist theo chiến thuật

- **Trend Long** — token momentum tăng, regime high_momentum
- **Breakout** — tăng mạnh + volume (setup breakout)
- **Pullback** — balanced, giảm nhẹ (vùng pullback)
- **Short** — regime risk_off, giảm mạnh
- **Low Risk** — biến động thấp, thanh khoản ổn
- **High Liquidity** — xếp theo volume 24h

Tài liệu thiết kế: `token_opportunity_ranking_engine.md`.
