# Expert Trading Decision Checklist for Cursor

Mục tiêu của file này không phải chỉ kiểm kê source đang có gì, mà buộc Cursor phải trả lời đúng câu hỏi quan trọng hơn:

> Hệ thống đã đủ khả năng **ra quyết định như một chuyên gia**, **thích nghi khi sai**, **tối ưu khi đúng**, và **học để lần sau quyết định tốt hơn chưa**?

Nếu chưa, Cursor phải mô tả rõ đang thiếu phần nào trong **tư duy**, **hành động**, **quản trị vị thế**, **học tập**, và **cơ chế tự sửa**.

---

## 1) Nguyên tắc audit bắt buộc

Cursor không được chỉ liệt kê file/module. Cursor phải truy từ đầu đến cuối một vòng đời quyết định:

1. Hệ thống nhìn thấy gì?
2. Hệ thống hiểu thị trường là gì?
3. Hệ thống chọn hành động nào?
4. Vì sao chọn hành động đó?
5. Sau khi vào lệnh, hệ thống theo dõi gì?
6. Nếu lỗ, hệ thống phản ứng thế nào?
7. Nếu lãi, hệ thống tối ưu thế nào?
8. Sau khi đóng lệnh, hệ thống học được gì?
9. Kiến thức đó có quay lại ảnh hưởng quyết định tương lai không?

Nếu thiếu bất kỳ bước nào, phải đánh dấu rõ.

### Nhãn bắt buộc
- **VERIFIED**: Có code chạy thật, có thể chỉ ra file/function/flow cụ thể.
- **PARTIAL**: Có một phần nhưng chưa đủ để hoạt động như chuyên gia.
- **MISSING**: Chưa có hoặc chỉ là ý tưởng/config rời rạc.
- **BROKEN**: Có nhưng đang sai, mâu thuẫn, hoặc không hoạt động đúng.

---

## 2) Điều user thực sự cần hệ thống làm được

Cursor phải audit theo đúng kỳ vọng sau, không được lệch sang kiểu “bot có vào lệnh là được”.

Hệ thống mong muốn phải có đủ 5 năng lực:

### A. Quyết định thông minh trước khi vào lệnh
Phải trả lời được:
- Token này có đáng trade không?
- Trade theo hướng nào? Long, short, hay đứng ngoài?
- Đây là setup gì? Breakout, pullback, reversal, mean reversion, scalp, trend continuation, range fade?
- Xác suất thắng đủ cao không?
- Reward/risk có đáng không?
- Có token nào khác rõ ràng hơn không?
- Có nên chờ thêm xác nhận thay vì vào ngay không?

### B. Quản trị thông minh sau khi vào lệnh
Phải trả lời được:
- Khi nào giữ?
- Khi nào thêm vị thế?
- Khi nào giảm vị thế?
- Khi nào dời SL?
- Khi nào chốt một phần?
- Khi nào thoát toàn bộ dù SL chưa chạm?

### C. Xử lý khi đang thua lỗ
Phải trả lời được:
- Lỗ do nhiễu ngắn hạn hay do thesis sai?
- Có nên giữ, giảm size, hedge, hay cắt ngay?
- Có nên cho thêm thời gian không?
- Cấu trúc thị trường đã đổi chưa?
- Vị thế này còn đúng với thesis ban đầu không?

### D. Tối ưu khi đang có lãi
Phải trả lời được:
- Đây mới chỉ là profit tạm thời hay trend thật sự đang chạy?
- Có nên để winner chạy tiếp không?
- Có nên dời stop để khóa lãi?
- Có nên scale-out từng phần?
- Có nên scale-in theo xu hướng nếu xác suất tăng?

### E. Học tập sau mỗi kết quả
Phải trả lời được:
- Vì sao lệnh thắng?
- Vì sao lệnh thua?
- Sai ở chọn token, chọn timing, chọn regime, hay quản trị lệnh?
- Sai do hệ thống, do dữ liệu, hay do thị trường bất thường?
- Lần sau rule nào cần sửa?
- Trọng số chiến lược nào cần tăng/giảm?

Nếu hệ thống chưa làm được các phần trên một cách có cấu trúc, chưa được gọi là “trade lab như chuyên gia”.

---

## 3) Audit lớp 1 — Nhận thức thị trường (Market Perception)

Cursor phải kiểm tra hệ thống có thật sự “nhìn thị trường như chuyên gia” không.

### 3.1. Dữ liệu đầu vào
Kiểm tra:
- Giá realtime
- OHLCV đa khung thời gian
- Volume, relative volume
- 24h change, volatility, ATR
- Funding rate
- Open interest
- Liquidation data
- BTC / ETH / market index context
- Sector/context (AI, meme, layer1, DeFi...)
- Correlation với BTC và thị trường chung

Đánh dấu từng mục: VERIFIED / PARTIAL / MISSING

### 3.2. Độ sâu bối cảnh
Hệ thống có phân biệt được:
- Market-wide regime
- Regime theo từng token
- Intraday vs swing context
- Trend mạnh vs pump yếu
- Breakout thật vs fake breakout
- Pullback khỏe vs breakdown sớm

Nếu chỉ dùng change_24h + volume + vài nến gần nhất thì phải ghi rõ là **PARTIAL**, chưa đủ tiêu chuẩn chuyên gia.

### 3.3. Token selection intelligence
Kiểm tra hệ thống có khả năng:
- bỏ qua token nhiễu
- ưu tiên token rõ xu hướng
- xếp hạng cơ hội theo xác suất + clarity
- loại token thanh khoản cao nhưng setup xấu
- không ép trade nếu không có edge

Nếu chỉ rank theo volume / % change / rules đơn giản thì ghi **PARTIAL**.

---

## 4) Audit lớp 2 — Tư duy quyết định (Decision Intelligence)

Cursor phải chỉ ra hệ thống ra quyết định bằng cái gì.

### 4.1. Có decision engine thống nhất không?
Phải kiểm tra:
- Ranking engine và execution engine có dùng chung logic không?
- Watchlist và lệnh thật có cùng nguồn quyết định không?
- Có một object quyết định trung tâm không?

Ví dụ mong muốn:

```python
Decision {
  symbol,
  regime,
  setup_type,
  direction,
  confidence,
  invalidation,
  entry_plan,
  stop_plan,
  tp_plan,
  manage_plan,
  no_trade_reason,
}
```

Nếu ranking một kiểu, execution một kiểu, ghi **BROKEN** hoặc **PARTIAL** tùy mức độ.

### 4.2. Hệ thống có biết “không làm gì” không?
Kiểm tra:
- Có nhánh NO_TRADE / WAIT / NEED_CONFIRMATION không?
- Có giải thích vì sao chưa trade không?
- Có tránh trade ép khi tín hiệu mờ không?

Hệ thống chuyên gia phải biết **đứng ngoài**.

### 4.3. Giải thích quyết định
Mỗi quyết định phải trả lời được:
- Vì sao vào lệnh?
- Vì sao không vào?
- Vì sao chọn long thay vì short?
- Vì sao chọn token này thay vì token khác?
- Xác nhận nào đã đủ?
- Invalidation là gì?

Nếu log chỉ ghi BUY / SELL / HOLD mà không ghi luận điểm, ghi **PARTIAL**.

---

## 5) Audit lớp 3 — Kế hoạch hành động (Action Plan)

Một quyết định chuyên gia không chỉ là “mua/bán”, mà là một kế hoạch hoàn chỉnh.

### 5.1. Entry plan
Kiểm tra:
- market entry hay limit entry
- đuổi giá hay chờ pullback
- có vùng vào lệnh không
- có nhiều kịch bản entry không
- có thời gian hiệu lực của setup không

### 5.2. Stop-loss plan
Kiểm tra:
- stop dựa trên cấu trúc hay % cứng
- invalidation logic có rõ không
- stop có thay đổi theo volatility không
- stop có khác nhau theo strategy không

### 5.3. Take-profit plan
Kiểm tra:
- TP theo R-multiple, structure, trailing hay hybrid
- có partial TP không
- có runner logic không
- có kế hoạch khi trend mạnh hơn kỳ vọng không

### 5.4. Position sizing plan
Kiểm tra:
- size theo confidence không
- size theo volatility không
- size theo risk budget không
- size theo portfolio exposure không

Nếu size đang fixed hoặc gần fixed, ghi **PARTIAL**.

---

## 6) Audit lớp 4 — Quản trị khi lệnh đang chạy (In-Trade Management)

Đây là phần rất quan trọng vì chuyên gia khác bot ở chỗ này.

### 6.1. Khi lệnh đang lỗ
Cursor phải kiểm tra hệ thống có 4 nhánh xử lý tách biệt không:
- **Hold**: thesis còn đúng, chỉ rung lắc
- **Reduce**: thesis còn phần nào đúng nhưng risk tăng
- **Exit**: thesis sai hoặc context đổi
- **Reverse / hedge (nếu có)**: thesis cũ sai và thesis ngược rõ ràng hơn

Không được chỉ có mỗi “đụng SL thì cắt”.

### 6.2. Khi lệnh đang lãi
Kiểm tra có các nhánh:
- giữ nguyên để winner chạy
- dời SL bảo vệ lợi nhuận
- chốt một phần
- scale-in thông minh nếu trend xác nhận thêm
- thoát sớm nếu có dấu hiệu exhaustion/reversal

Nếu chỉ có TP cứng và trailing đơn giản, ghi **PARTIAL**.

### 6.3. Thay đổi theo diễn biến mới
Hệ thống có cập nhật quyết định khi có dữ liệu mới không?
- funding đổi mạnh
- BTC đảo chiều
- volume cạn
- breakout fail
- regime chuyển từ trending sang choppy

Nếu vào lệnh xong rồi gần như máy chạy cố định đến SL/TP, ghi **PARTIAL**.

---

## 7) Audit lớp 5 — Xử lý thua lỗ (Loss Intelligence)

Cursor phải kiểm tra sau một lệnh thua, hệ thống có phân loại nguyên nhân không.

### 7.1. Loss classification
Mỗi lệnh thua nên được phân loại ít nhất một trong các nhóm:
- Sai hướng
- Sai timing
- Sai regime
- Sai token selection
- Sai size
- Quản trị lệnh kém
- Stop quá chặt
- Giữ quá lâu
- Data/context thiếu
- Thị trường bất thường

Nếu journal chưa lưu được loại lỗi, ghi **MISSING** hoặc **PARTIAL**.

### 7.2. Cải thiện sau thua lỗ
Kiểm tra hệ thống có thể làm gì sau khi thua:
- giảm confidence strategy đó
- giảm size cho điều kiện tương tự
- yêu cầu thêm confirmation
- blacklist pattern xấu trong ngắn hạn
- điều chỉnh threshold
- điều chỉnh score của token class / regime / setup

Nếu chỉ lưu PnL và viết log, chưa phải học thật.

---

## 8) Audit lớp 6 — Tối ưu khi đang đúng (Win Intelligence)

Nhiều hệ thống biết cắt lỗ nhưng không biết tối đa hóa winner.

### 8.1. Win optimization
Kiểm tra:
- có đo MFE không
- có biết thoát quá sớm không
- có trailing theo structure không
- có tách “quick scalp win” và “trend winner” không
- có giữ runner cho trend mạnh không

### 8.2. Học từ lệnh thắng
Kiểm tra:
- setup thắng nào hiệu quả nhất
- regime nào hợp nhất với từng strategy
- token class nào dễ ăn nhất
- thời điểm nào trong ngày hiệu quả nhất
- entry type nào hiệu quả hơn

Nếu không có analytics này, ghi **MISSING** hoặc **PARTIAL**.

---

## 9) Audit lớp 7 — Học tập vòng kín (Closed-Loop Learning)

Đây là phần phân biệt “có journal” với “biết tiến hóa”.

### 9.1. Learning loop tối thiểu phải có
- ghi lại decision context trước lệnh
- ghi kết quả thật sau lệnh
- so sánh kỳ vọng vs thực tế
- xác định nguyên nhân
- cập nhật trọng số / threshold / rule
- dùng cập nhật đó cho quyết định kế tiếp

Nếu thiếu bước cuối cùng, chỉ là reporting, chưa phải learning loop.

### 9.2. Mức độ học
Đánh giá theo 4 cấp:
- **Level 0**: chỉ log
- **Level 1**: có thống kê thắng/thua
- **Level 2**: có reflection / score adjustment thủ công hoặc bán tự động
- **Level 3**: có adaptive weights áp vào cycle sau
- **Level 4**: closed-loop thực sự, có guardrail, tự tối ưu trong biên an toàn

Cursor phải xác định hệ thống đang ở level nào và nêu bằng chứng.

---

## 10) Audit lớp 8 — Portfolio Intelligence

Chuyên gia không nhìn từng lệnh rời rạc.

Kiểm tra hệ thống có hay không:
- tổng risk toàn portfolio
- exposure theo hướng long/short
- exposure theo sector
- correlation limit
- BTC beta / market beta awareness
- max drawdown theo ngày/tuần
- kill switch theo market regime thay vì ngưỡng cứng duy nhất

Nếu chỉ có stop từng lệnh + kill switch global đơn giản, ghi **PARTIAL**.

---

## 11) Audit lớp 9 — Tính giải thích được (Explainability)

Mỗi quyết định phải có thể xuất ra bản giải thích dễ đọc:

- Market state hiện tại là gì
- Token này đang ở setup gì
- Vì sao hành động được chọn
- Điều kiện nào làm quyết định bị vô hiệu
- Sau đó cần theo dõi tín hiệu gì tiếp
- Nếu sai sẽ xử lý thế nào
- Nếu đúng sẽ tối ưu thế nào

Nếu hệ thống không xuất được “decision narrative”, chưa phải expert-grade.

---

## 12) Đầu ra bắt buộc Cursor phải nộp sau audit

Cursor phải xuất đúng 5 phần sau:

### Phần A — Bản đồ hiện trạng thực tế
Liệt kê module nào đang đảm nhiệm:
- perception
- decision
- execution
- management
- learning

### Phần B — Full decision flow hiện tại
Viết lại từ đầu đến cuối:
- input nào vào
- qua hàm nào
- ra quyết định gì
- lệnh chạy ra sao
- sau đó học kiểu gì

### Phần C — Khoảng cách với hệ thống chuyên gia
Chia rõ:
- đã có gì
- còn thiếu gì
- phần nào là giả thông minh / heuristic đơn giản

### Phần D — Danh sách lỗi quyết định quan trọng
Ví dụ:
- ranking khác execution
- không có no-trade intelligence
- không phân biệt drawdown noise với thesis invalidation
- không tối ưu winner
- không có closed-loop learning

### Phần E — Kế hoạch nâng cấp theo ưu tiên
- **P0**: bắt buộc để có decision engine đúng
- **P1**: nâng chất lượng quản trị lệnh
- **P2**: nâng thành adaptive expert system

---

## 13) Mẫu kết luận Cursor phải trả lời thẳng

Cursor bắt buộc phải kết luận theo form này:

### 13.1. Hệ thống hiện tại là gì?
Chọn một:
- Rule-based bot
- Advanced automation lab
- Semi-adaptive trading system
- Expert-grade decision system

### 13.2. Hệ thống đã đủ “như chuyên gia” chưa?
Trả lời thẳng: Có / Chưa

### 13.3. Nếu chưa, thiếu phần gì nhất?
Phải nêu 3 thiếu hụt lớn nhất.

### 13.4. Nếu để chạy tiền thật quy mô lớn, rủi ro lớn nhất là gì?
Nêu rõ risk kỹ thuật và risk quyết định.

---

## 14) Checklist siêu ngắn để không bị lạc hướng

Trước khi kết thúc audit, Cursor phải tự hỏi 10 câu này:

1. Hệ thống có thực sự biết khi nào **không nên trade** không?
2. Hệ thống có lý do rõ ràng cho từng lệnh không?
3. Hệ thống có phân biệt **đang lỗ do nhiễu** hay **do thesis sai** không?
4. Hệ thống có biết **giữ winner** tốt hơn không?
5. Hệ thống có biết **thoát sớm khi sai** không?
6. Hệ thống có biết **tăng/giảm size** theo chất lượng cơ hội không?
7. Hệ thống có học được **vì sao thắng/thua** không?
8. Hệ thống có biến bài học đó thành quyết định mới không?
9. Hệ thống có quản trị ở cấp **portfolio** không?
10. Nếu một chuyên gia nhìn log hệ thống, họ có hiểu vì sao hệ thống hành động như vậy không?

Nếu trả lời “không” cho nhiều câu, chưa đạt chuẩn mong muốn.

---

## 15) Kết luận mục tiêu thật sự

Mục tiêu không phải xây một bot biết vào lệnh.

Mục tiêu là xây một hệ thống có chu trình đầy đủ:

**Nhìn thị trường → hiểu bối cảnh → ra quyết định có luận điểm → hành động có kế hoạch → thích nghi khi thị trường thay đổi → xử lý đúng khi lỗ hoặc lãi → rút kinh nghiệm → áp dụng bài học vào quyết định tiếp theo.**

Đó mới là định nghĩa gần đúng của một **Trading Lab thông minh như chuyên gia**.
