# Kiến trúc · Day 24 · Track 3 · L3A

## 1. Tổng quan

`day24 run` nạp bộ 100 case và chạy từng case theo thứ tự. Coordinator nhận đầu vào,
tra đơn được tham chiếu, định tuyến theo nội dung khiếu nại rồi tổng hợp evidence và áp luật
nghiệp vụ. Verifier kiểm kết quả trước khi trả lại cho CLI để kiểm JSON Schema và ghi output.

```text
Input → Coordinator → Agent chuyên trách → Kết luận nháp → Verifier → Output
                         ↓                        ↓          ↓
                   MCP Evidence Gateway          Trace ←─────┘
```

## 2. Phạm vi của từng agent

| Actor | Input | Quyền gọi MCP | Handoff |
|---|---|---|---|
| Coordinator | Case, ID đơn trong input, lời khách | Không gọi trực tiếp | Giao việc và ghép kết quả theo nhánh nghiệp vụ |
| Order | ID đơn hoặc seller lấy từ item của đơn | `get_order`, `get_order_items`, `get_seller` | Trạng thái đơn, thời điểm hẹn giao, item, phí vận chuyển và seller |
| Payment | ID đơn | `get_payments` | Capture, mã ủy quyền, giá trị và mã giao dịch |
| Shipment | ID đơn | `get_shipment` | Thời điểm bàn giao, giao thực tế, ID hãng vận chuyển |
| Refund | ID đơn | `get_refunds` | Trạng thái, tiền hoàn, hạn xử lý và giao dịch liên quan |
| Policy | Chủ đề phù hợp với nhánh đang điều tra | `get_policy` | Quy tắc thanh toán, hoàn tiền, giao trễ, SLA hoặc ưu tiên nguồn |
| Verifier | Kết luận nháp và sổ evidence của case | Không gọi tool | Chấp nhận hoặc chuyển sang điều tra thêm |

## 3. Giao tiếp giữa các agent

Các vai trò là những bước trong cùng một workflow bất đồng bộ. Tác vụ chứa actor nhận việc,
`case_id`, tool và tham số lấy từ input hoặc evidence trước đó. Nhóm truy vấn trả dữ liệu đã
kiểm hợp đồng MCP về coordinator. Trace ghi `task_assigned`, `tool_result_consumed` và `handoff`
cùng actor, tool và ref; bản ghi được đối chiếu theo `case_id`. Các bước tiến một chiều, mỗi case
theo một nhánh chính. Gateway áp timeout và retry có giới hạn cho từng lời gọi.

## 4. Vòng đời evidence

MCP client kiểm evidence envelope trước khi trả kết quả. Workflow ghi ref vào sổ riêng của
case và ghi sự kiện agent dùng kết quả. Trạng thái, số tiền và thời điểm lấy từ evidence theo
từng miền. Kết quả `found=false` được trích dẫn khi thực thể không tồn tại. Ref trong output
đến từ các tool đã gọi với cùng `case_id`; CLI bỏ cache case khi hoàn tất. Trace chỉ ghi thông tin
quan sát được của workflow. Lệnh `package` ghép bản ghi audit tương ứng vào ZIP.

## 5. Xử lý lỗi

| Tình huống | Xử lý |
|---|---|
| Timeout, 503, 429 | Gateway thử tối đa 3 lần tổng cộng, có timeout, backoff và jitter. CLI tạo fallback `insufficient_evidence` khi hết lần thử và tiếp tục case sau. |
| Không tìm thấy hoặc sai phạm vi | Gateway xử lý lỗi xác định mà không retry. Nếu MCP trả `found=false` như một kết quả hợp lệ, workflow giữ ref và ghi lý do thiếu evidence. |
| Evidence envelope sai schema | MCP client loại kết quả. Lỗi gateway được CLI ghi nhận thành fallback. |
| Ngày giao xung đột | Policy agent hỏi `data_sources`. Workflow dùng ngày từ shipment khi chính sách xác nhận carrier có thẩm quyền và ghi lựa chọn ở `data_conflicts`. |
| Kết luận không đủ dữ liệu hoặc không qua verifier | Ghi lý do ở `verification_completed`, chuyển sang `needs_investigation` và đề xuất hoàn 0 BRL. |

## 6. Kiểm tra trước khi chốt

Verifier kiểm tổng dòng hoàn theo cent BRL, sự phù hợp giữa trạng thái và hành động, ID thực thể
đã lấy từ evidence, ref thuộc phạm vi case, confidence trong [0, 1], và xử lý thận trọng khi
thiếu bằng chứng. CLI kiểm schema đầu ra trước khi lưu. Nghiệp vụ dùng ngày lịch để tính giao
trễ và so cả giờ khi xét thời điểm bàn giao cho hãng vận chuyển.

## 7. Tái lập

Workflow dùng luật xác định, Python 3.11 và dependency theo `pyproject.toml`. CLI xử lý tuần tự,
gateway truy vấn theo từng nhánh và mock server tiêm lỗi ngẫu nhiên. Các số đo được lưu dưới dạng
kết quả quan sát của từng lượt chạy. Chạy `pytest -q`, `day24 validate-inputs`, `day24 mock-server`
và `day24 run --note "dev"` để kiểm tra. Dùng `day24 simulate` để so sánh offline, rồi chạy lần
cuối với server ở `fault=0` trước khi đóng gói.
