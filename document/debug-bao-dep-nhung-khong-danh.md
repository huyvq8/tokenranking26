# Báo điểm vào đẹp nhưng hệ thống không đánh lệnh — Chẩn đoán

## Log cần xem (Worker chạy mỗi 10s)

1. **`[Cycle] symbols=1 | tin_hieu=0 | mo_lenh=0 | tu_choi=0`**  
   - Nếu **tin_hieu=0** mọi cycle: Worker **không** nhận được signal (trong khi Dashboard vẫn hiển thị "long tốt").  
   - Nguyên nhân thường gặp:
     - **Thời điểm khác nhau**: Dashboard lấy giá/regime lúc mở trang; Worker lấy giá lúc chạy cycle. Giá/volume/regime thay đổi → điều kiện strategy không còn thỏa (vd. `change_24h` không còn > 3 cho trend_following).
     - **Bộ lọc 4h**: Nếu bật `use_4h_trend_filter`, long chỉ vào khi nến 4h tăng (close ≥ open). Nến 4h đỏ → signal bị bỏ qua, không vào `signals_fired`.
     - **Token classification**: Strategy bị chặn theo profile (log có `STRATEGY_BLOCKED_BY_PROFILE`). Với SIREN thường vẫn cho phép trend_following.

2. **`SIGNAL_CANDIDATE symbol=SIREN strategy=trend_following side=long entry=... price_now=...`**  
   - Nếu có dòng này: Cycle **có** signal. Bước tiếp theo sẽ là volatility → risk → sizing → mở lệnh hoặc từ chối.

3. **`[Cycle] Tin hieu SIREN (trend_following) nhung risk tu choi: ...`**  
   - Signal có nhưng bị **từ chối**. Lý do thường:
     - **max_concurrent_trades**: Đã đủ số lệnh tối đa (vd. 3).
     - **Daily loss limit**: Lỗ trong ngày vượt ngưỡng.
     - **Kill switch**: Daily R âm quá ngưỡng.
     - **Consecutive loss**: Quá N lệnh thua liên tiếp (cấu hình v5).
     - **Position size too small**: Sau risk/sizing < 25 USD.
     - **volatility_guard**: ATR/giá quá cao (block hoặc giảm size rồi size < 25).

4. **`OPENING_POSITION symbol=SIREN strategy=trend_following side=long size_usd=...`**  
   - Hệ thống **đã** quyết định mở lệnh. Nếu vẫn không thấy lệnh trên sàn → lỗi khi gọi Binance (xem log exception sau dòng này).

5. **`[Cycle] Bo qua SIREN: ...`**  
   - Signal có nhưng bị **skip** (không tính là "từ chối" risk): đã có vị thế cùng symbol/chiến lược, giá ngoài vùng đẹp, v.v.

## Điều kiện để trend_following (long) bật

- `regime == "high_momentum"` (từ `change_24h` + `volume_24h`).
- `change_24h > 3`.
- Nếu `use_4h_trend_filter = True`: nến 4h gần nhất phải xanh (close ≥ open).

## Việc nên làm ngay

1. Chạy Worker, quan sát vài cycle (30s–1 phút).  
2. Kiểm tra:
   - Có dòng **SIGNAL_CANDIDATE** cho SIREN không?
   - Có dòng **OPENING_POSITION** không?
   - Có dòng **Tin hieu ... nhung risk tu choi** không? (nếu có thì đọc lý do.)
3. Nếu **không có SIGNAL_CANDIDATE**: signal chỉ đúng tại thời điểm Dashboard; khi Worker chạy, regime/giá/4h không còn thỏa. Có thể bật log mức INFO cho `core.orchestration.cycle` và xem `TOKEN_FEATURES_BUILT` / `STRATEGY_ROUTED` để đối chiếu regime và allowed strategies.
4. Nếu **có SIGNAL_CANDIDATE** nhưng có **tu_choi**: kiểm tra config (max_concurrent_trades, daily loss, kill switch, volatility_guard, base_risk_pct) và số dư/slot còn lại.

## Tóm tắt

| Log | Ý nghĩa |
|-----|--------|
| tin_hieu=0 | Cycle không có signal (regime/giá/4h/strategy khác với lúc Dashboard hiển thị "đẹp"). |
| SIGNAL_CANDIDATE | Có signal; nếu sau đó không thấy OPENING_POSITION thì bị reject hoặc skip (xem dòng tu_choi / Bo qua). |
| Tin hieu ... nhung risk tu choi | Risk/volatility/sizing từ chối — đọc reason. |
| OPENING_POSITION | Đã gọi mở lệnh; nếu không thấy lệnh trên sàn thì lỗi API/exception. |
