# Cursor Checklist – Kiểm tra đúng hiện trạng hoạt động và full luồng tư duy / hành động / học tập của Trading Lab

## Mục tiêu của checklist

Tài liệu này dùng để bắt Cursor **không được đoán**, mà phải đi theo quy trình kiểm tra có bằng chứng để trả lời đúng 4 câu hỏi trước khi sửa tiếp hệ thống:

1. **Hệ thống hiện đang làm gì thật sự?**
2. **Hệ thống đang suy nghĩ theo logic nào trước khi ra quyết định?**
3. **Hệ thống đã hành động thế nào sau khi có quyết định?**
4. **Hệ thống có học được gì từ kết quả hay chưa? Nếu chưa thì thiếu ở đâu?**

Mục tiêu cuối cùng là buộc Cursor tạo ra một bản đánh giá trung thực:

- cái gì đã hoạt động
- cái gì chỉ mới có khung
- cái gì đang sai logic
- cái gì còn thiếu để tiến tới “trade lab thông minh như chuyên gia”

---

# Nguyên tắc bắt buộc

## 1. Không được suy đoán
Cursor phải kiểm tra bằng code, config, DB, log, API, dashboard, scheduler, execution path.

Mọi nhận định đều phải gắn với ít nhất một trong các nguồn sau:

- source code
- config thực tế
- schema DB
- dữ liệu DB thực tế
- log cycle thực tế
- UI/dashboard thực tế
- hành vi runtime thực tế

Nếu chưa có bằng chứng, phải ghi rõ:

> Chưa xác minh được từ source/runtime, không được kết luận mạnh.

## 2. Phải tách rõ 4 lớp
Khi audit, Cursor phải tách riêng:

- **State hiện tại**: hệ thống đang có gì
- **Decision logic**: hệ thống nghĩ thế nào
- **Action flow**: hệ thống làm gì sau khi nghĩ
- **Learning loop**: hệ thống học gì sau khi làm

Không được trộn lẫn các lớp này.

## 3. Phải chỉ ra “đường đi thật” của dữ liệu và quyết định
Không chỉ mô tả module, mà phải lần được full flow:

market data -> feature -> regime -> ranking/evaluate -> risk -> execution -> order state -> pnl -> journal/report -> next cycle

## 4. Mọi kết luận phải có nhãn mức độ
Mỗi kết luận phải gắn một nhãn:

- **VERIFIED** = đã xác minh từ code/runtime
- **PARTIAL** = thấy một phần, chưa end-to-end
- **MISSING** = chưa thấy triển khai
- **BROKEN** = có triển khai nhưng sai hoặc không nối được full flow

---

# Deliverable mà Cursor phải xuất ra

Cursor phải tạo ra 1 file Markdown mới, ví dụ:

`docs/audit/trading-lab-current-state-check.md`

File này bắt buộc có đủ các phần:

1. Executive summary
2. Kiến trúc runtime hiện tại
3. Luồng dữ liệu và quyết định thật sự
4. Checklist hiện trạng theo module
5. Checklist tư duy quyết định của hệ thống
6. Checklist hành động thực tế của hệ thống
7. Checklist học tập / cải thiện / phản tư
8. Các điểm lệch giữa “kỳ vọng chuyên gia” và “thực tế hiện tại”
9. Danh sách lỗi / thiếu / rủi ro
10. Việc nên làm tiếp theo theo P0 / P1 / P2

---

# Phần A – Kiểm tra kiến trúc và runtime hiện tại

## A1. Xác minh các service thật sự tồn tại
Cursor phải kiểm tra:

- Dockerfile
- docker-compose.yml
- app entrypoints
- worker entrypoints
- dashboard entrypoints
- env usage

Cần trả lời rõ:

- Có những service nào?
- Service nào là core?
- Service nào chỉ để UI?
- Service nào chạy cycle?
- Service nào thực thi order?
- Service nào chỉ hỗ trợ cache hoặc persistence?

Checklist:

- [ ] Xác minh `api` chạy từ file nào
- [ ] Xác minh `worker` chạy từ file nào
- [ ] Xác minh `dashboard` chạy từ file nào
- [ ] Xác minh Postgres dùng cho bảng nào
- [ ] Xác minh Redis đang dùng cho cache, queue hay chỉ dự phòng
- [ ] Xác minh có scheduler thực sự chạy cycle hay không
- [ ] Xác minh có websocket market feed hay chỉ polling REST
- [ ] Xác minh có live trading Binance Futures thật hay chỉ paper/sim
- [ ] Xác minh testnet/mainnet được bật từ config nào

Yêu cầu output:

- sơ đồ service hiện tại
- vai trò từng service
- file nguồn khởi động từng service
- nhãn VERIFIED / PARTIAL / MISSING cho từng điểm

---

# Phần B – Kiểm tra luồng dữ liệu đầu vào

## B1. Market data vào hệ thống bằng cách nào
Cursor phải truy ra:

- module fetch ticker
- module fetch klines
- module websocket nếu có
- timeframe nào được dùng
- cache refresh ra sao
- stale data được xử lý thế nào

Checklist:

- [ ] Tìm function lấy ticker 24h
- [ ] Tìm function lấy OHLCV / klines
- [ ] Liệt kê timeframe đang dùng thật sự
- [ ] Xác minh nguồn dữ liệu: Binance / CMC / cache / DB
- [ ] Xác minh refresh interval cho dữ liệu nhanh
- [ ] Xác minh refresh interval cho dữ liệu chậm
- [ ] Xác minh có fallback khi API lỗi không
- [ ] Xác minh có rate limit handling không
- [ ] Xác minh dữ liệu được chuẩn hóa trước khi dùng chưa
- [ ] Xác minh trường hợp missing candle / NaN / empty data được xử lý chưa

Cần kết luận rõ:

- Hệ thống đang dùng dữ liệu nào để ra quyết định thật sự
- Dữ liệu đó đủ hay chưa để suy nghĩ như chuyên gia

---

# Phần C – Kiểm tra feature engineering và market understanding

## C1. Hệ thống có “hiểu thị trường” ở mức nào
Cursor phải tìm tất cả feature / indicator / regime signal đang có.

Checklist:

- [ ] Liệt kê indicator hiện có
- [ ] Liệt kê signal hiện có
- [ ] Liệt kê regime hiện có
- [ ] Xác minh feature nào dùng cho ranking
- [ ] Xác minh feature nào dùng cho execution
- [ ] Xác minh feature nào chỉ hiển thị dashboard
- [ ] Xác minh có volatility feature không
- [ ] Xác minh có liquidity feature không
- [ ] Xác minh có trend structure feature không
- [ ] Xác minh có momentum exhaustion / reversal detection không
- [ ] Xác minh có multi-timeframe context không
- [ ] Xác minh có volume confirmation không
- [ ] Xác minh có market breadth / sector context không
- [ ] Xác minh có BTC-led market context không

Cursor phải trả lời:

- Hệ thống đang đọc thị trường như một rule engine đơn giản hay đã có context engine
- Regime là thật sự hữu ích hay chỉ là gắn nhãn sơ bộ

---

# Phần D – Kiểm tra “tư duy quyết định” của hệ thống

Đây là phần quan trọng nhất. Cursor phải lần ra **đúng chuỗi suy nghĩ hiện tại** trước khi hệ thống mở / giữ / đóng / scale vị thế.

## D1. Quyết định cơ hội (Opportunity Decision)
Checklist:

- [ ] Xác minh function tạo candidate / opportunity
- [ ] Xác minh ranking engine chạy từ file nào
- [ ] Xác minh latest_candidates có được execution dùng trực tiếp không
- [ ] Xác minh execution tự đánh giá lại riêng không
- [ ] Xác minh recommended_strategy được tính ở đâu
- [ ] Xác minh long/short bias đến từ đâu
- [ ] Xác minh bias có thống nhất giữa ranking và execution không

Câu hỏi bắt buộc phải trả lời:

1. Một token được đưa vào watchlist bằng điều kiện nào?
2. Một token được vào lệnh bằng điều kiện nào?
3. Hai điều kiện đó có dùng chung một decision engine không?
4. Nếu không dùng chung, chúng lệch ở đâu?

## D2. Quyết định vào lệnh
Checklist:

- [ ] Xác minh function evaluate entry
- [ ] Xác minh có bao nhiêu strategy thật sự đang active
- [ ] Xác minh từng strategy cần điều kiện gì
- [ ] Xác minh strategy nào hỗ trợ short
- [ ] Xác minh strategy nào chỉ là placeholder
- [ ] Xác minh có confidence score không
- [ ] Xác minh có priority strategy không
- [ ] Xác minh có conflict resolution khi nhiều strategy mâu thuẫn không
- [ ] Xác minh có regime filter trước khi cho strategy fire không
- [ ] Xác minh có cooldown per symbol không
- [ ] Xác minh có block khi spread/slippage cao không

Cursor phải mô tả lại bằng ngôn ngữ dễ đọc:

> Hiện tại trước khi vào lệnh, hệ thống nghĩ theo thứ tự nào từ A đến Z.

## D3. Quyết định giữ lệnh
Checklist:

- [ ] Xác minh logic HOLD được tính thế nào
- [ ] Xác minh có trailing logic không
- [ ] Xác minh có proactive exit không
- [ ] Xác minh có partial TP không
- [ ] Xác minh có move SL không
- [ ] Xác minh có review vị thế theo chu kỳ không
- [ ] Xác minh có re-score vị thế đang mở không
- [ ] Xác minh có flip bias khi tín hiệu đảo chiều mạnh không

## D4. Quyết định scale-in
Checklist:

- [ ] Xác minh có scale-in engine riêng không
- [ ] Xác minh max_scale_in_times lấy từ đâu
- [ ] Xác minh scale-in dựa trên điều kiện chuyên gia hay chỉ quota
- [ ] Xác minh có dùng total risk budget không
- [ ] Xác minh có dùng ATR/volatility để tính khoảng add không
- [ ] Xác minh có dùng unrealized PnL / locked profit không
- [ ] Xác minh Binance mode có chặn nhiều vị thế cùng symbol không
- [ ] Xác minh hedge mode / one-way mode ảnh hưởng thế nào

Cursor phải kết luận rõ:

- scale-in hiện là smart hay mechanical
- đang đúng theo mục tiêu chiến lược hay chưa

## D5. Quyết định đóng lệnh
Checklist:

- [ ] Xác minh đóng lệnh do TP
- [ ] Xác minh đóng lệnh do SL
- [ ] Xác minh đóng lệnh do proactive exit
- [ ] Xác minh đóng lệnh do kill switch
- [ ] Xác minh đóng lệnh do đảo chiều regime
- [ ] Xác minh đóng lệnh tay / manual action có được log đúng không
- [ ] Xác minh reason_exit được lưu không

---

# Phần E – Kiểm tra risk engine thật sự

## E1. Risk control cấp lệnh
Checklist:

- [ ] Xác minh position sizing đang tính theo gì
- [ ] Xác minh SL có bắt buộc không
- [ ] Xác minh TP có bắt buộc không
- [ ] Xác minh R multiple có được tính không
- [ ] Xác minh phí giao dịch có được tính vào risk không
- [ ] Xác minh slippage có được giả lập không
- [ ] Xác minh max position per symbol
- [ ] Xác minh max concurrent positions
- [ ] Xác minh leverage lấy từ config nào

## E2. Risk control cấp danh mục
Checklist:

- [ ] Xác minh max total exposure
- [ ] Xác minh max long exposure
- [ ] Xác minh max short exposure
- [ ] Xác minh exposure by sector/theme
- [ ] Xác minh correlation control
- [ ] Xác minh BTC market beta / market-wide risk
- [ ] Xác minh daily drawdown limit
- [ ] Xác minh kill switch logic
- [ ] Xác minh kill switch có theo ngày / tuần / toàn cục không

Cursor phải kết luận:

- risk engine hiện tại là “bot level”, “good systematic”, hay “near professional”
- thiếu gì để đạt portfolio-grade risk management

---

# Phần F – Kiểm tra execution và đồng bộ với sàn

## F1. Paper vs live
Checklist:

- [ ] Xác minh paper engine ở file nào
- [ ] Xác minh live Binance Futures engine ở file nào
- [ ] Xác minh switch paper/live lấy từ config nào
- [ ] Xác minh testnet/mainnet lấy từ config nào
- [ ] Xác minh create order path
- [ ] Xác minh reduce/close order path
- [ ] Xác minh TP/SL order được đặt thật trên sàn hay chỉ nội bộ
- [ ] Xác minh order status sync từ sàn về DB
- [ ] Xác minh position sync từ sàn về DB
- [ ] Xác minh partial fill được xử lý chưa
- [ ] Xác minh retry khi order fail
- [ ] Xác minh lỗi Binance -4130 / hedging / one-way được xử lý thế nào

## F2. Tính toàn vẹn sau execution
Checklist:

- [ ] Xác minh sau khi gửi lệnh thì DB cập nhật thế nào
- [ ] Xác minh dashboard có đọc đúng trạng thái mới không
- [ ] Xác minh cycle sau có thấy đúng vị thế đang mở không
- [ ] Xác minh PnL đã chốt / chưa chốt có khớp nguồn nào
- [ ] Xác minh số dư khả dụng / equity lấy từ đâu

---

# Phần G – Kiểm tra trạng thái dữ liệu và mô hình DB

## G1. DB có đủ để phản ánh “trí nhớ hệ thống” không
Checklist:

- [ ] Liệt kê toàn bộ bảng quan trọng
- [ ] Xác minh bảng positions
- [ ] Xác minh bảng trades
- [ ] Xác minh bảng orders
- [ ] Xác minh bảng strategy_runs / cycle_logs nếu có
- [ ] Xác minh bảng journal / reflections nếu có
- [ ] Xác minh bảng daily snapshots nếu có
- [ ] Xác minh bảng candidate history nếu có
- [ ] Xác minh bảng error log / audit log nếu có

## G2. Chất lượng dữ liệu học tập
Checklist:

- [ ] Có lưu setup_type không
- [ ] Có lưu market_regime lúc vào lệnh không
- [ ] Có lưu reason_entry không
- [ ] Có lưu reason_exit không
- [ ] Có lưu confidence score không
- [ ] Có lưu max favorable excursion không
- [ ] Có lưu max adverse excursion không
- [ ] Có lưu hold time không
- [ ] Có lưu slippage / fee thực tế không
- [ ] Có lưu snapshot equity theo ngày không

Cursor phải kết luận:

- DB hiện tại đủ cho báo cáo cơ bản hay đủ cho self-improvement

---

# Phần H – Kiểm tra dashboard và tính minh bạch vận hành

## H1. Dashboard có phản ánh đúng sự thật vận hành không
Checklist:

- [ ] Liệt kê các widget / chỉ số chính
- [ ] Xác minh nguồn dữ liệu của từng chỉ số
- [ ] Xác minh cash / realized pnl / unrealized pnl / equity
- [ ] Xác minh open positions count
- [ ] Xác minh watchlist / ranking đang đọc từ đâu
- [ ] Xác minh có hiển thị reason của mỗi quyết định không
- [ ] Xác minh có timeline cycle không
- [ ] Xác minh có alert lỗi vận hành không
- [ ] Xác minh có trang audit trade / decision trace không

Cursor phải trả lời:

- dashboard hiện là monitor số liệu hay đã là explainable trading cockpit

---

# Phần I – Kiểm tra “hành động học tập” của hệ thống

Đây là phần thường bị ngộ nhận là “có AI = có học”. Cursor phải kiểm tra thật kỹ.

## I1. Hệ thống có học tự động không
Checklist:

- [ ] Có module reflection engine không
- [ ] Có daily report AI không
- [ ] Có recommendation engine không
- [ ] Có backtest / replay engine không
- [ ] Có performance by strategy không
- [ ] Có auto disable strategy kém không
- [ ] Có auto tune threshold không
- [ ] Có auto adjust position size theo chất lượng chiến lược không
- [ ] Có phân tích chuỗi thua / drawdown pattern không
- [ ] Có rút kinh nghiệm thành config mới không

## I2. Nếu không học tự động, đang ở mức nào
Cursor phải phân loại chính xác một trong ba mức:

1. **No learning**
   - chỉ log và hiển thị
2. **Human-assisted learning**
   - có dữ liệu để con người xem và chỉnh tay
3. **Closed-loop learning**
   - hệ thống tự cập nhật hành vi dựa trên kết quả quá khứ

Không được nói “có AI” nếu chưa chứng minh được closed-loop learning thật sự.

---

# Phần J – Kiểm tra khoảng cách giữa “hệ thống hiện tại” và “chuyên gia thực chiến”

Cursor phải lập bảng 3 cột:

- Năng lực chuyên gia kỳ vọng
- Hiện trạng hệ thống
- Mức độ chênh lệch

Bắt buộc có ít nhất các dòng sau:

- đọc regime thị trường
- chọn token có xác suất tốt nhất
- đồng bộ ranking với execution
- timing entry đa khung thời gian
- quản trị vốn theo risk budget
- scale-in thông minh
- quản trị danh mục theo correlation
- đóng lệnh chủ động khi edge suy yếu
- journaling và reflection sau giao dịch
- học từ lịch sử để thay đổi hành vi tương lai

---

# Phần K – Checklist kết luận cuối cùng

Cuối file audit, Cursor bắt buộc phải trả lời dứt khoát các câu sau:

## K1. Hệ thống hiện tại là gì?
Chọn 1 trong các mức:

- [ ] rule-based bot cơ bản
- [ ] advanced automated trading system
- [ ] semi-professional trading lab
- [ ] expert-grade trading operating system

Phải giải thích vì sao.

## K2. Hệ thống đã có full luồng tư duy chưa?
- [ ] chưa có
- [ ] có một phần
- [ ] có nhưng rời rạc
- [ ] có và thống nhất end-to-end

## K3. Hệ thống đã có full luồng hành động chưa?
- [ ] chưa có
- [ ] có cho paper trade
- [ ] có cho live trade nhưng chưa chắc chắn
- [ ] có hoàn chỉnh và traceable

## K4. Hệ thống đã có full luồng học tập chưa?
- [ ] chưa có
- [ ] chỉ có log/report
- [ ] có reflection hỗ trợ con người
- [ ] có closed-loop learning

## K5. Điều gì là nút thắt lớn nhất hiện nay?
Cursor phải chọn tối đa 3 nút thắt lớn nhất, ví dụ:

- decision engine chưa thống nhất
- risk engine chưa ở mức portfolio
- chưa có learning loop thật sự
- execution sync chưa hoàn chỉnh
- thiếu dữ liệu journal chất lượng cao

---

# Phần L – Cách Cursor phải đề xuất bước tiếp theo

Sau khi audit xong, Cursor chỉ được đề xuất roadmap theo format này:

## P0 – phải làm ngay để biết đúng hệ thống đang chạy ra sao
Ví dụ:

- thêm decision trace log
- thêm cycle snapshot
- thêm reason_entry / reason_exit
- map ranking decision với execution decision

## P1 – phải làm để hệ thống ra quyết định đúng hơn
Ví dụ:

- unified decision engine
- multi-timeframe confirmation
- smart scale-in theo risk budget

## P2 – phải làm để hệ thống học như chuyên gia
Ví dụ:

- trade journal engine
- reflection engine
- strategy scoring and adaptive sizing

Lưu ý: không được nhảy vào code trước khi hoàn thành audit hiện trạng.

---

# Prompt giao việc trực tiếp cho Cursor

Dưới đây là prompt có thể đưa nguyên văn cho Cursor:

```md
Hãy audit toàn bộ hệ thống Trading Lab theo checklist này và tạo file `docs/audit/trading-lab-current-state-check.md`.

Yêu cầu bắt buộc:
1. Không đoán. Mọi kết luận phải có bằng chứng từ code, config, DB, log hoặc runtime.
2. Phải tách riêng 4 lớp: state hiện tại, decision logic, action flow, learning loop.
3. Phải lần full luồng thật sự từ market data -> feature -> regime -> opportunity/ranking -> entry decision -> risk -> execution -> pnl -> journal/report -> next cycle.
4. Mỗi mục phải gắn nhãn VERIFIED / PARTIAL / MISSING / BROKEN.
5. Phải trả lời dứt khoát hệ thống hiện tại đang ở level nào: bot cơ bản / advanced automated trading system / semi-professional trading lab / expert-grade trading operating system.
6. Phải chỉ ra tối đa 3 nút thắt lớn nhất.
7. Chỉ sau khi audit xong mới được đề xuất P0 / P1 / P2.

Khi audit, hãy kiểm tra đầy đủ:
- service runtime
- data input flow
- feature/regime logic
- ranking vs execution consistency
- entry/hold/scale-in/exit logic
- risk engine cấp lệnh và cấp portfolio
- paper/live execution sync
- DB schema và data quality
- dashboard explainability
- journal/reflection/learning loop

Kết quả phải là một tài liệu trung thực, không tô hồng, không suy diễn.
```

---

# Kết luận sử dụng

Dùng file này khi bạn muốn Cursor **dừng sửa bừa**, quay về kiểm tra đúng hiện trạng trước, rồi mới quyết định:

- sửa gì
- sửa ở đâu
- thứ tự ưu tiên
- và có thật sự đang tiến gần tới một hệ thống giao dịch cấp chuyên gia hay chưa
