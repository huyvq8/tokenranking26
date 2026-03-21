# Capital Split Module – Fast Trading Sub-Portfolio (30%)

## 1. Mục tiêu

Tài khoản tổng được chia thành 2 nguồn vốn vận hành song song:

- **Core Capital (70%)**: vốn chính, ưu tiên chiến lược chọn lọc, giữ lệnh có chất lượng cao hơn, hạn chế overtrade.
- **Fast Capital (30%)**: vốn đánh nhanh, chốt nhanh, cắt lỗ nhỏ, cho phép nhiều lệnh nhỏ, mục tiêu tạo dòng lợi nhuận ngắn hạn đều đặn.

Tài liệu này mô tả cách tích hợp **Fast Capital Mode** vào hệ thống trading hiện tại.

---

## 2. Triết lý vận hành của Fast Capital

Fast Capital không nhằm ăn sóng lớn. Nó phục vụ các mục tiêu sau:

- khai thác cơ hội ngắn hạn có xác suất cao
- chốt lời nhanh thay vì nuôi kỳ vọng lớn
- cắt lỗ sớm, không kéo dài thời gian giữ lệnh
- chấp nhận nhiều lệnh nhỏ miễn tổng thể ngày hoặc tuần dương
- ưu tiên ổn định kỳ vọng hơn là một vài lệnh thắng rất lớn

### Nguyên tắc cốt lõi

- **thắng nhanh**: có lợi nhuận nhỏ là sẵn sàng chốt
- **thua nhỏ**: lệnh sai phải thoát sớm
- **nhiều lệnh nhỏ**: không all-in, không phụ thuộc một lệnh
- **chọn market regime phù hợp**: chỉ trade khi có lợi thế rõ
- **đóng lệnh đúng bản chất scalping**: không biến scalp thành swing

---

## 3. Kiến trúc phân bổ vốn

## 3.1. Tổng vốn

```text
TOTAL_CAPITAL = 100%
CORE_CAPITAL = 70%
FAST_CAPITAL = 30%
```

## 3.2. Ví dụ

Nếu tổng vốn là **1000 USDT**:

- Core Capital = 700 USDT
- Fast Capital = 300 USDT

## 3.3. Nguyên tắc tách biệt

Fast Capital phải được quản trị như một **sub-portfolio** độc lập:

- PnL riêng
- risk budget riêng
- max open positions riêng
- daily loss limit riêng
- journal riêng
- ranking/entry filter riêng

Không được để engine dùng chung logic vốn rồi vô tình lấy thêm tiền từ Core Capital để cứu lệnh scalp.

---

## 4. Định nghĩa Fast Capital Mode

## 4.1. Mục tiêu lợi nhuận

Fast Capital ưu tiên:

- TP nhỏ: khoảng **0.4% – 1.2%** mỗi lệnh
- SL nhỏ: khoảng **0.25% – 0.7%** mỗi lệnh
- thời gian giữ lệnh ngắn: **5 phút – 90 phút** tùy timeframe

## 4.2. Kỳ vọng

Mô hình kỳ vọng không dựa vào R:R thật lớn, mà dựa vào:

- win rate cao
- execution nhanh
- hạn chế lệnh xấu
- tránh để lệnh nhỏ chuyển thành lỗ lớn

Ví dụ acceptable profile:

- average win: +0.7%
- average loss: -0.45%
- win rate mục tiêu: 58% – 70%

---

## 5. Chiến lược phù hợp cho Fast Capital

Fast Capital chỉ nên kích hoạt cho các chiến lược ngắn hạn sau.

## 5.1. Breakout Momentum Scalp

Dùng khi:

- market vào trạng thái **high_momentum**
- range hẹp trước breakout
- volume tăng rõ
- giá phá đỉnh hoặc đáy gần nhất với lực đi tiếp

Điều kiện điển hình:

- biên độ sideway ngắn đủ chặt
- volume hiện tại >= 1.5x median volume gần nhất
- breakout không quá xa khỏi vùng nén
- không chase nếu candle đã kéo quá mạnh

Phù hợp nhất cho token có:

- thanh khoản tốt
- spread thấp
- biến động ngắn hạn mạnh

## 5.2. Pullback Scalp

Dùng khi:

- trend ngắn hạn rõ
- giá hồi về EMA/VWAP/vùng demand-supply ngắn hạn
- cấu trúc trend chưa gãy

Điều kiện điển hình:

- EMA nhanh nằm trên EMA chậm cho long, ngược lại cho short
- pullback nông, không phá swing structure chính
- xuất hiện nến xác nhận bật lại

## 5.3. Range Reversion Scalp

Dùng khi:

- market sideway rõ
- biên trên và biên dưới được test nhiều lần
- không có dấu hiệu breakout mạnh sắp xảy ra

Điều kiện điển hình:

- volume không tăng đột biến tại biên
- có rejection rõ ở support/resistance
- entry gần mép range, không vào giữa range

---

## 6. Những chiến lược không phù hợp cho Fast Capital

Không nên dùng 30% Fast Capital cho:

- swing hold nhiều giờ đến nhiều ngày
- trung bình giá thua lỗ kiểu martingale
- gồng lỗ với niềm tin “sẽ hồi”
- token thanh khoản thấp, spread lớn
- token có funding/basis bất lợi mạnh
- trade theo cảm tính khi không có tín hiệu rõ

---

## 7. Cấu hình rủi ro cho Fast Capital

## 7.1. Risk per trade

Khuyến nghị:

- rủi ro mỗi lệnh = **0.25% – 0.6% trên Fast Capital**, không tính trên Total Capital

Ví dụ với 300 USDT Fast Capital:

- risk/trade = 0.5% fast capital = 1.5 USDT

## 7.2. Max concurrent positions

Khuyến nghị:

- tối đa **2 – 5 lệnh đồng thời** tùy chất lượng signal
- mặc định an toàn: **3 lệnh mở cùng lúc**

## 7.3. Daily stop

Khuyến nghị:

- dừng Fast Capital trong ngày nếu chạm **-2% đến -3% Fast Capital**
- hoặc nếu thua liên tiếp **4 – 6 lệnh**

Ví dụ với 300 USDT:

- stop day ở khoảng -6 đến -9 USDT

## 7.4. Drawdown control

Nếu Fast Capital drawdown vượt ngưỡng:

- giảm size còn 50%
- siết chặt filter entry
- tạm khóa breakout chase
- chỉ giữ lại setup A+

---

## 8. Quy tắc sizing cho Fast Capital

## 8.1. Công thức chuẩn

```text
position_size = risk_amount / stop_distance_pct
```

Trong đó:

- `risk_amount` = Fast Capital x risk_per_trade
- `stop_distance_pct` = khoảng cách từ entry đến stop loss

## 8.2. Ví dụ

- Fast Capital = 300 USDT
- risk_per_trade = 0.5% => 1.5 USDT
- stop_distance = 0.45%

```text
position_size ≈ 1.5 / 0.0045 = 333.33 USDT notional
```

Sau đó giới hạn lại theo:

- leverage cho phép
- max notional per symbol
- available margin
- liquidity/slippage filter

## 8.3. Giới hạn an toàn

Cần thêm các cap sau:

- `max_notional_per_fast_trade`
- `max_total_fast_exposure`
- `max_symbol_exposure_fast`

Ví dụ:

```text
max_total_fast_exposure = 1.5x fast_capital
max_symbol_exposure_fast = 0.5x fast_capital
```

---

## 9. Bộ lọc vào lệnh cho Fast Capital

Fast Capital không được phép vào lệnh chỉ vì có tín hiệu sơ bộ. Cần có **Fast Entry Checklist**.

## 9.1. Checklist chung

- market regime hợp với chiến lược
- token có thanh khoản đủ tốt
- spread không quá rộng
- volume xác nhận
- không gần news/event nguy hiểm nếu có nguồn dữ liệu
- không vào ngay sau cây nến quá dài nếu RR xấu
- không trùng quá nhiều vị thế cùng nhóm token tương quan cao

## 9.2. Checklist breakout scalp

- có vùng nén rõ
- breakout còn sớm, chưa chạy quá xa
- volume spike đủ mạnh
- không gặp kháng cự lớn quá gần
- stop có thể đặt ngắn và logic

## 9.3. Checklist pullback scalp

- trend chính còn nguyên
- có vùng hồi đẹp
- có nến xác nhận
- RR tối thiểu vẫn đạt ngưỡng cho phép

## 9.4. Checklist range scalp

- range còn hiệu lực
- entry sát mép range
- có rejection / wick / failed break
- chưa có dấu hiệu sắp mở rộng biến động lớn

---

## 10. Quy tắc thoát lệnh của Fast Capital

## 10.1. Take Profit

Fast Capital ưu tiên chốt lời gần:

- TP1 mặc định: **0.4% – 0.8%**
- TP2 mở rộng: **0.8% – 1.2%** nếu momentum tốt

Có thể áp dụng:

- chốt toàn bộ một phần lớn ở TP1
- dời SL về hòa vốn sau khi đạt ngưỡng lợi nhuận tối thiểu

## 10.2. Stop Loss

Nguyên tắc:

- SL phải tồn tại ngay khi vào lệnh
- SL ngắn, logic theo cấu trúc
- không nới SL chỉ vì hy vọng

## 10.3. Time Stop

Đây là phần rất quan trọng cho lối đánh nhanh:

- nếu sau **N nến** lệnh không đi theo hướng kỳ vọng thì thoát
- ví dụ:
  - 5m chart: thoát nếu sau 3–6 nến không chạy
  - 15m chart: thoát nếu sau 2–4 nến không chạy

## 10.4. Early Exit

Thoát sớm nếu:

- volume xác nhận suy yếu nhanh
- breakout thất bại
- xuất hiện rejection mạnh ngược hướng
- funding/open interest/orderflow bất lợi nếu có data

---

## 11. Fast Capital Portfolio Rules

## 11.1. Chỉ giao dịch token thuộc whitelist

Chỉ cho Fast Capital trade các token đạt chuẩn:

- thanh khoản tốt
- khớp lệnh ổn
- biến động đủ để scalp
- spread nhỏ
- phí/funding chấp nhận được

## 11.2. Hạn chế tương quan

Không nên mở cùng lúc nhiều lệnh có tương quan mạnh, ví dụ:

- cùng nhóm AI/meme/L1
- cùng chuyển động theo BTC dominance hoặc alt momentum

## 11.3. Ưu tiên opportunity ranking

Fast Capital nên kết nối với Token Opportunity Ranking Engine để chọn ra token có:

- volume acceleration
- expansion potential
- clean structure
- regime phù hợp nhất cho scalp

---

## 12. Logic tích hợp vào hệ thống hiện tại

## 12.1. Kiến trúc module đề xuất

```text
capital_allocator/
  split_manager.py
  portfolio_budget.py

strategies/
  fast_capital/
    fast_signal_router.py
    breakout_scalp.py
    pullback_scalp.py
    range_scalp.py

risk/
  fast_risk_manager.py
  fast_daily_guard.py

execution/
  fast_execution_policy.py

journal/
  fast_trade_journal.py
  fast_reflection.py
```

## 12.2. Vai trò từng module

### split_manager.py

Nhiệm vụ:

- chia tổng vốn thành core và fast
- theo dõi equity từng pool
- cập nhật lại tỷ trọng nếu có rule rebalance

### portfolio_budget.py

Nhiệm vụ:

- trả ra available capital cho từng sub-portfolio
- tính risk budget còn lại trong ngày
- giới hạn tổng exposure

### fast_signal_router.py

Nhiệm vụ:

- nhận regime hiện tại
- map regime sang chiến lược phù hợp
- loại bỏ strategy không khớp ngữ cảnh

Pseudo logic:

```python
if regime == "high_momentum":
    use breakout_scalp
elif regime == "trending":
    use pullback_scalp
elif regime == "sideways":
    use range_scalp
else:
    no_trade
```

### fast_risk_manager.py

Nhiệm vụ:

- tính size theo Fast Capital
- enforce SL nhỏ
- chặn overexposure
- chặn trùng symbol / tương quan cao

### fast_daily_guard.py

Nhiệm vụ:

- stop trading khi vượt daily loss limit
- stop trading khi loss streak quá dài
- hạ size khi drawdown tăng

### fast_execution_policy.py

Nhiệm vụ:

- chọn entry order type phù hợp
- tránh chase quá xa
- đặt TP/SL ngay sau fill
- hỗ trợ time-stop và break-even

### fast_trade_journal.py

Nhiệm vụ:

- lưu toàn bộ lệnh scalp
- ghi nguyên nhân vào lệnh / thoát lệnh
- đo hold time, MFE, MAE, slippage, win rate

### fast_reflection.py

Nhiệm vụ:

- cuối ngày đánh giá setup nào hiệu quả
- lọc token nào hợp scalp nhất
- đề xuất tinh chỉnh threshold

---

## 13. Data model đề xuất

## 13.1. Portfolio bucket

```json
{
  "portfolio_id": "fast_capital",
  "capital_ratio": 0.30,
  "equity": 300.0,
  "available_margin": 220.0,
  "daily_pnl": 4.8,
  "daily_loss_limit_pct": 0.03,
  "status": "active"
}
```

## 13.2. Fast trade config

```json
{
  "enabled": true,
  "capital_ratio": 0.30,
  "risk_per_trade_pct": 0.005,
  "max_concurrent_positions": 3,
  "max_symbol_exposure_pct": 0.50,
  "max_total_exposure_pct": 1.50,
  "daily_loss_limit_pct": 0.03,
  "loss_streak_pause": 5,
  "tp1_pct": 0.006,
  "tp2_pct": 0.010,
  "sl_pct_min": 0.0025,
  "sl_pct_max": 0.007,
  "time_stop_bars_5m": 4,
  "time_stop_bars_15m": 3,
  "move_sl_to_be_after_tp1": true
}
```

## 13.3. Fast trade journal

```json
{
  "trade_id": "...",
  "portfolio": "fast_capital",
  "symbol": "SIRENUSDT",
  "side": "long",
  "strategy": "breakout_scalp",
  "regime": "high_momentum",
  "entry": 0.1234,
  "stop_loss": 0.1228,
  "take_profit": 0.1242,
  "exit": 0.1240,
  "pnl": 1.12,
  "pnl_pct": 0.74,
  "hold_minutes": 18,
  "exit_reason": "tp1_hit",
  "mfe_pct": 0.95,
  "mae_pct": -0.21
}
```

---

## 14. Luồng xử lý đề xuất

## 14.1. Pre-trade

1. lấy tổng equity
2. split ra core và fast
3. kiểm tra daily guard của Fast Capital
4. lấy token ranking
5. xác định regime theo token
6. route sang strategy phù hợp
7. chạy checklist entry
8. tính size theo fast risk
9. gửi lệnh
10. đặt TP/SL

## 14.2. In-trade

1. theo dõi fill
2. theo dõi MFE/MAE
3. kích hoạt break-even nếu đạt ngưỡng
4. áp dụng time-stop nếu đi ngang quá lâu
5. thoát sớm nếu breakout fail

## 14.3. Post-trade

1. ghi journal
2. cập nhật daily pnl fast capital
3. cập nhật loss streak / win streak
4. đánh giá hiệu quả token + setup
5. điều chỉnh ranking score nội bộ nếu cần

---

## 15. Quy tắc rebalance giữa 2 nguồn vốn

Không nên rebalance liên tục từng lệnh. Chỉ rebalance theo chu kỳ:

- cuối ngày
- cuối tuần
- hoặc khi chênh lệch lớn vượt ngưỡng

### Gợi ý rule

- mặc định giữ ratio 70/30 theo equity gốc
- nếu Fast Capital tăng mạnh, có thể:
  - giữ nguyên như một pool tăng trưởng riêng
  - hoặc chuyển bớt lợi nhuận sang Core Capital
- nếu Fast Capital drawdown mạnh, có thể:
  - tạm giảm ratio từ 30% xuống 20%
  - chỉ mở lại 30% sau chuỗi hiệu suất tốt

---

## 16. KPI cần theo dõi riêng cho Fast Capital

Bắt buộc đo riêng các chỉ số sau:

- total trades
- win rate
- avg win
- avg loss
- expectancy
- profit factor
- max intraday drawdown
- average hold time
- pnl theo strategy
- pnl theo symbol
- pnl theo regime
- loss streak max
- breakout success rate
- pullback success rate
- time-stop frequency

---

## 17. Nguyên tắc tối ưu dần

Fast Capital là nơi phù hợp để học nhanh từ dữ liệu thực tế. Hệ thống nên có cơ chế:

- giảm điểm token nào hay false breakout
- tăng điểm token nào hay cho clean momentum
- giảm size ở khung giờ hiệu suất thấp
- tăng ưu tiên setup có win rate cao theo thống kê 30–100 lệnh gần nhất

Không tối ưu theo vài lệnh thắng thua lẻ tẻ. Chỉ điều chỉnh khi đủ mẫu dữ liệu.

---

## 18. Guardrails bắt buộc

Fast Capital tuyệt đối không được:

- gồng lỗ không SL
- nhân size để gỡ lệnh thua
- mở thêm lệnh thua mà không có scale-in rule rõ
- dùng chung stop budget của Core Capital
- giữ lệnh scalp qua đêm nếu không có quy tắc riêng
- trade token thiếu thanh khoản chỉ vì nhìn biên lợi nhuận hấp dẫn

---

## 19. Pseudo implementation

```python
class CapitalSplitManager:
    def __init__(self, total_equity: float, fast_ratio: float = 0.30):
        self.total_equity = total_equity
        self.fast_ratio = fast_ratio
        self.core_ratio = 1.0 - fast_ratio

    def get_fast_capital(self) -> float:
        return self.total_equity * self.fast_ratio

    def get_core_capital(self) -> float:
        return self.total_equity * self.core_ratio


class FastCapitalController:
    def __init__(self, config, ranking_engine, regime_engine, risk_manager, daily_guard):
        self.config = config
        self.ranking_engine = ranking_engine
        self.regime_engine = regime_engine
        self.risk_manager = risk_manager
        self.daily_guard = daily_guard

    def evaluate_symbol(self, symbol, market_data, fast_capital):
        if not self.daily_guard.can_trade():
            return None

        regime = self.regime_engine.detect(symbol, market_data)
        strategy = self.route_strategy(regime)
        if strategy is None:
            return None

        signal = strategy.generate_signal(symbol, market_data)
        if not signal or not signal.is_valid:
            return None

        position_plan = self.risk_manager.build_position_plan(
            fast_capital=fast_capital,
            entry=signal.entry,
            stop=signal.stop,
            symbol=symbol,
        )
        return position_plan

    def route_strategy(self, regime):
        if regime == "high_momentum":
            return BreakoutScalpStrategy()
        if regime == "trending":
            return PullbackScalpStrategy()
        if regime == "sideways":
            return RangeScalpStrategy()
        return None
```

---

## 20. Config đề xuất cho hệ thống hiện tại

```json
{
  "capital_split": {
    "enabled": true,
    "core_ratio": 0.70,
    "fast_ratio": 0.30,
    "rebalance_mode": "daily"
  },
  "fast_capital": {
    "enabled": true,
    "allowed_strategies": [
      "breakout_scalp",
      "pullback_scalp",
      "range_scalp"
    ],
    "risk_per_trade_pct": 0.005,
    "max_concurrent_positions": 3,
    "max_symbol_exposure_pct": 0.50,
    "max_total_exposure_pct": 1.50,
    "daily_loss_limit_pct": 0.03,
    "loss_streak_pause": 5,
    "tp1_pct": 0.006,
    "tp2_pct": 0.010,
    "sl_pct_min": 0.0025,
    "sl_pct_max": 0.007,
    "time_stop_bars": {
      "5m": 4,
      "15m": 3
    },
    "break_even": {
      "enabled": true,
      "trigger_profit_pct": 0.004,
      "offset_pct": 0.0005
    },
    "filters": {
      "min_liquidity": true,
      "max_spread_bps": 20,
      "volume_spike_required_for_breakout": true,
      "avoid_overextended_entry": true,
      "correlation_guard": true
    }
  }
}
```

---

## 21. Kết luận

Fast Capital 30% là một lớp vận hành riêng để tạo lợi nhuận ngắn hạn đều hơn, nhưng chỉ hiệu quả khi được quản trị như một danh mục độc lập với:

- sizing đúng theo risk
- daily guard rõ ràng
- strategy phù hợp regime
- TP/SL nhỏ nhưng dứt khoát
- journal và reflection tách riêng

Mục tiêu cuối cùng không phải là thắng mọi lệnh, mà là:

- thua nhỏ
- thắng nhanh
- lặp lại đều
- giữ tổng expectancy dương

Khi tích hợp đúng, Fast Capital có thể đóng vai trò như **profit generator ngắn hạn**, trong khi Core Capital tiếp tục giữ vai trò danh mục chính ổn định hơn.

