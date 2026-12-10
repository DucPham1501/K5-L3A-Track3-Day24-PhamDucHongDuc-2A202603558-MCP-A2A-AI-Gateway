# Báo cáo Day 24 · Track 3 · Phạm Đức Hồng Đức · 2A202603558

Fork: https://github.com/DucPham1501/K5-L3A-Track3-Day24-PhamDucHongDuc-2A202603558-MCP-A2A-AI-Gateway

## 0. Dự đoán trước thí nghiệm

Commit dự đoán: `f8ca764`.

Lượt phát triển `dev` xác nhận workflow xử lý đủ 100 case. Dùng quy mô khoảng 350 lời gọi
để dự đoán. Với xác suất lỗi mỗi lần thử là *p* và tối đa 3 lần thử, số lần gọi lại kỳ vọng
cho mỗi yêu cầu xấp xỉ *p + p²*. Xác suất một yêu cầu cạn retry xấp xỉ *p³*. Case bị fallback
có thể dừng sớm, nên tổng số yêu cầu đã tiếp nhận có thể giảm.

| Điều kiện | Dự đoán `retries` | Dự đoán `fallback_cases` | Cơ chế |
|---|---:|---:|---|
| `fault=0` | 0 | 0 | Server không tiêm 503. |
| `fault=0.05` | khoảng 18 | 0 | Mỗi lời gọi có khoảng 5,25% lần gọi lại kỳ vọng; chuỗi 3 lỗi hiếm. |
| `fault=0.2` | khoảng 84 | khoảng 3 | Mỗi lời gọi có khoảng 24% lần gọi lại kỳ vọng; khoảng 0,8% yêu cầu cạn retry. |

Ở `fault=0`, cả retry và fallback đều đúng dự đoán. Ở `fault=0.05`, đo được 20 retry
thay cho khoảng 18 và 0 fallback đúng dự đoán. Ở `fault=0.2`, đo được 80 retry và 2 fallback
so với khoảng 84 và 3. Tiêm lỗi ngẫu nhiên làm số lần lỗi dao động. Khi một case fallback,
các lời gọi còn lại của case dừng, nên điều kiện `fault=0.2` có 345 yêu cầu thay vì 351 ở
`fault=0`.

## 1. Thí nghiệm độ bền

Số đo lấy từ `results/runs.csv`. Mỗi lượt chạy nhận cùng 100 case.

| `note` | `workflow_sha` | `requests` | `server_calls` | `retries` | `failures` | `fallback_cases` |
|---|---|---:|---:|---:|---:|---:|
| `fault=0` | `03e8c1c67402` | 351 | 351 | 0 | 0 | 0 |
| `fault=0.05` | `03e8c1c67402` | 351 | 371 | 20 | 0 | 0 |
| `fault=0.2` | `03e8c1c67402` | 345 | 425 | 80 | 2 | 2 |
| `final` | `03e8c1c67402` | 351 | 351 | 0 | 0 | 0 |

- Trong lượt `fault=0.05`, retry hấp thụ 20 lỗi tạm thời và không có case rơi vào fallback.
  Ở `fault=0.2`, 2 lời gọi vẫn lỗi sau 3 lần thử, tạo 2 fallback.
- Các lượt này có 0 cache hit. Mỗi retry làm tăng `server_calls` mà không tăng
  `requests`, nên chênh lệch là 20 ở `fault=0.05` và 80 ở `fault=0.2`.
- Ở `fault=0.2`, `L3A_MOCK_021` cạn retry tại `get_order_items`, thiếu phí vận chuyển
  và hạn bàn giao để quyết định. `L3A_MOCK_063` cạn retry ngay tại `get_order`.
  Cả hai lượt điều tra kết thúc ở `insufficient_evidence` với đề xuất hoàn 0 BRL.
- Lượt `dev` dùng để kiểm workflow trước thí nghiệm. Mỗi điều kiện lỗi chính thức chạy một
  lần. Sau đó khởi động server ở `fault=0` cho lượt `final` theo quy cách nộp bài.

## 2. Naive và resilient

Số liệu từ `day24 simulate`. Cột lượt gọi là số lời gọi MCP của mỗi kịch bản.

| Kịch bản | Naive | Lượt gọi | Resilient | Lượt gọi | Retry | Dedup | Provider cuối |
|---|---|---:|---|---:|---:|---:|---|
| `happy_path` | OK | 4 | OK | 4 | 0 | 0 | — |
| `transient_timeout` | CRASH | 2 | OK | 3 | 1 | 0 | — |
| `server_503_twice` | CRASH | 1 | OK | 4 | 2 | 0 | — |
| `hung_call` | OK | 2 | OK | 3 | 1 | 0 | — |
| `full_outage` | CRASH | 2 | FALLBACK | 4 | 2 | 0 | — |
| `not_found` | CRASH | 1 | FALLBACK | 1 | 0 | 0 | — |
| `bad_response` | CRASH | 2 | FALLBACK | 2 | 0 | 0 | — |
| `duplicate_calls` | OK | 5 | OK | 2 | 0 | 3 | — |
| `llm_primary_down` | CRASH | 1 | OK | 1 | 0 | 0 | `secondary` |
| `llm_bad_json` | CRASH | 1 | OK | 1 | 0 | 0 | `secondary` |
| `llm_all_down` | CRASH | 1 | FALLBACK | 1 | 0 | 0 | `rule_fallback` |

Trong `server_503_twice`, naive dừng ở lời gọi MCP đầu tiên. `ResilientGateway` nhận diện 503
là lỗi tạm thời; 2 lần retry giúp workflow mô phỏng hoàn thành sau 4 lượt gọi MCP. Trong
`duplicate_calls`, khóa idempotency theo case, tool và tham số giúp số lượt gọi MCP giảm từ
5 còn 2 cho cùng nhóm tác vụ. Các dòng LLM là thử nghiệm của simulator; workflow điều tra
100 case dùng luật Python.

## 3. Phân tích 3 case

### 3.1 Thiếu evidence · `L3A_MOCK_007`

Khách nói đã trả tiền và chưa nhận được phản hồi. Order agent gọi `get_order` và nhận
`found=false` ở ref `ev_MOCK_EpS5oP3vzOwn4N8j-E2j7XC-3_csWQH1`. Evidence xác nhận rằng
nguồn đơn hàng không tìm thấy ID được tham chiếu, nên hệ thống chưa thể kiểm chứng khoản thanh
toán. Output là `insufficient_evidence`, confidence 0,20, hoàn 0 BRL và chuyển kiểm tra thủ công.

### 3.2 Xung đột nguồn · `L3A_MOCK_021`

Khách nói hàng giao trễ 22 ngày. `get_order` ghi giao ngày 08/01/2018, trong khi
`get_shipment` ghi ngày 09/01/2018. Policy agent hỏi `data_sources` và chọn shipment;
`data_conflicts` ghi lại hai nguồn và nguồn được chọn. Ngày hẹn 18/12/2017 cho mức trễ
22 ngày lịch. Shipment ghi bàn giao lúc 18:59:01 ngày 29/11/2017, trước hạn 03:31:44 ngày
04/12/2017 của item. Kết luận `late_delivery_logistics`, confidence 0,90, trách nhiệm
thuộc Loggi và hoàn 14,10 BRL tiền vận chuyển theo chính sách.

| Agent và tool | Ref của lượt cuối |
|---|---|
| Order · `get_order` | `ev_MOCK_sPGmwiIdgqqzybJa9Rdbx3jFKCbLO5QS` |
| Shipment · `get_shipment` | `ev_MOCK_HOh6ZWpUb_3kaEQcGmwiAqZW8k2BCmNH` |
| Order · `get_order_items` | `ev_MOCK_I6mXsV3GwEuetz4cwebSXgUly3j4yiE9` |
| Policy · `get_policy(data_sources)` | `ev_MOCK_szeAeGH4yMfaVfXbwMX4PzxGiDzkRNeI` |
| Policy · `get_policy(late_delivery)` | `ev_MOCK_TNIDsvp9id71vzjm33iAicGvuiAmyLOp` |

### 3.3 Chưa chắc về kênh hoàn tiền · `L3A_MOCK_047`

Khách hỏi tiền hoàn của đơn đã hủy. Order agent gọi `get_order`, ref
`ev_MOCK_8yoyPqRvk1xB80JV6wMVA3SQLmKN2Dld`. Refund agent gọi `get_refunds`, ref
`ev_MOCK_kGsVZb9KS620uVjTtbM3LUGcfXpM82sb`, thấy khoản 517,64 BRL đã lỗi với
`failure_reason=account_closed`. Policy agent dùng `get_policy(refund_sla)`, ref
`ev_MOCK_Hx9x-er7Zs6uycmh-x2327zYKj8rx7aj`. Theo chính sách, output là `refund_failed`,
confidence 0,95, đề xuất phát hành lại đủ 517,64 BRL và ghi bên chịu trách nhiệm là
`payment_provider`. Evidence không có ID cổng thanh toán và chưa cho biết kênh nào nhận được
tiền sau khi tài khoản đã đóng. Nếu dùng trong vận hành, tôi sẽ thêm bước xác nhận đích nhận
trước khi thực hiện hoàn lại.

## 4. Giới hạn của mô phỏng

| Phần mô phỏng | Hệ quả đối với kết luận |
|---|---|
| Đơn hàng Olist và tình huống tổng hợp | Các nhánh trừ tiền trùng và hoàn tiền phản ánh các dấu hiệu có trong bộ bài. Khả năng phân biệt trên giao dịch thực cần dữ liệu thực về hệ thống thanh toán đang dùng. |
| Lời khiếu nại sinh từ mẫu tiếng Anh | Từ khóa định tuyến được đánh giá trên các mẫu này. Phạm vi đó chưa đo khả năng hiểu tin nhắn tự do, đa ngôn ngữ hoặc nhiều vấn đề trong cùng case. |
| MCP local và lỗi 503 tiêm theo xác suất | Số retry và fallback mô tả các lượt chạy local. Sự cố kéo dài, lỗi tương quan hoặc giới hạn lưu lượng thật có thể cho tỷ lệ fallback khác. |
| Scorer theo ràng buộc của bài lab | Schema và provenance có thể kiểm cục bộ. Chất lượng theo đáp án của khóa học phụ thuộc scorer; mức hữu ích cho nhân viên CSKH cần đánh giá riêng. |

## 5. Ghi nhận hỗ trợ

Dùng Codex để đọc đề, hỗ trợ thiết kế và triển khai Python, chạy kiểm tra và soạn báo cáo từ kết
quả thực tế. Tài liệu đã dùng gồm README, hướng dẫn nghiệp vụ, schema công khai và tài liệu
Evidence Gateway của khóa học. Workflow chạy bằng luật xác định.
