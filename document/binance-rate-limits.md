# Binance API – Giới hạn và cách dự án kiểm soát

## Giới hạn chính (theo IP)

| Nguồn | Giới hạn | Ghi chú |
|-------|----------|--------|
| **Futures (fapi)** | 2.400 request/phút | Mặc định; tài khoản VIP cao hơn |
| **Spot** | 6.000 weight/phút | Mỗi endpoint có weight riêng |
| **429** | Trả về khi vượt limit | Header `Retry-After` (giây) |
| **418** | IP bị khóa tạm thời | 2 phút–3 ngày nếu vi phạm lặp lại |

## Cách dự án hạn chế gọi API

1. **Quotes (giá 24h/price)**  
   Cache **10 giây** theo danh sách symbol. Cùng watchlist trong 10s chỉ gọi 1 lần.

2. **Nến (klines)**  
   Cache theo **interval**:
   - **1h**: 60s  
   - **5m**: 30s  
   - **4h**: 300s (5 phút)  
   - **15m**: 45s  

   Cùng symbol + interval + limit trong TTL → dùng cache, không gọi lại.

3. **Bộ lọc xu hướng 4h**  
   Khi bật `use_4h_trend_filter` (config): chỉ gọi nến 4h khi có tín hiệu vào lệnh; nến 4h dùng cache 5 phút nên tối đa ~1 request/symbol/5 phút.

4. **Xử lý 429**  
   - **Quotes**: gặp 429 → đợi `Retry-After` (clamp 10–120s) → gửi lại 1 lần.  
   - **Klines**: tương tự; nếu vẫn lỗi mà có cache cũ thì trả về cache thay vì fail.

## Khuyến nghị vận hành

- **Watchlist**: nên ≤ 20–30 symbol để mỗi cycle không gọi quá nhiều batch quotes.  
- **Số vị thế mở**: mỗi cycle gọi klines 1h **2 lần/symbol** (review + pattern). Nên ≤ 10–15 vị thế mở đồng thời.  
- **Cycle interval**: 10s an toàn; nếu tăng (vd 30s, 60s) sẽ giảm thêm số request/phút.  
- **Dashboard**: refresh nhiều vẫn an toàn nhờ cache 1h (60s) và 5m (30s).

## Thêm dữ liệu “chuyên gia” (4h, 15m)

- **4h**: đã hỗ trợ qua `get_klines_4h()` và bộ lọc `use_4h_trend_filter` (chỉ vào long khi nến 4h tăng, short khi nến 4h giảm). Cache 5 phút.  
- **15m**: có thể bật sau với cache 45s nếu cần (chỉ thêm khi thực sự dùng để tránh tăng request).
