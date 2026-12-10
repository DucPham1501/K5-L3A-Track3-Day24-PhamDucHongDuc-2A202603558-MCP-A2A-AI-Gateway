# Báo cáo Day 24 · Track 3 · Phạm Đức Hồng Đức · 2A202603558

Fork: https://github.com/DucPham1501/K5-L3A-Track3-Day24-PhamDucHongDuc-2A202603558-MCP-A2A-AI-Gateway

## 0. Dự đoán trước thí nghiệm

Lượt phát triển `dev` xác nhận workflow xử lý đủ 100 case. Dùng quy mô khoảng 350 lời gọi
để dự đoán. Với xác suất lỗi mỗi lần thử là *p* và tối đa 3 lần thử, số lần gọi lại kỳ vọng
cho mỗi yêu cầu xấp xỉ *p + p²*. Xác suất một yêu cầu cạn retry xấp xỉ *p³*. Case bị fallback
có thể dừng sớm, nên tổng số yêu cầu đã tiếp nhận có thể giảm.

| Điều kiện | Dự đoán `retries` | Dự đoán `fallback_cases` | Cơ chế |
|---|---:|---:|---|
| `fault=0` | 0 | 0 | Server không tiêm 503. |
| `fault=0.05` | khoảng 18 | 0 | Mỗi lời gọi có khoảng 5,25% lần gọi lại kỳ vọng; chuỗi 3 lỗi hiếm. |
| `fault=0.2` | khoảng 84 | khoảng 3 | Mỗi lời gọi có khoảng 24% lần gọi lại kỳ vọng; khoảng 0,8% yêu cầu cạn retry. |

## 1. Thí nghiệm độ bền

## 2. Naive và resilient

## 3. Phân tích 3 case

## 4. Giới hạn của mô phỏng

## 5. Ghi nhận hỗ trợ

Dùng Codex để đọc đề, hỗ trợ thiết kế và triển khai Python, chạy kiểm tra và soạn báo cáo từ kết
quả thực tế. Tài liệu đã dùng gồm README, hướng dẫn nghiệp vụ, schema công khai và tài liệu
Evidence Gateway của khóa học. Workflow chạy bằng luật xác định.
