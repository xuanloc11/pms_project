# Trợ lý AI nội bộ PMS

Chatbot dùng OpenAI Responses API để nhận diện ý định và trích tham số bằng JSON
Structured Outputs. Flask chọn công cụ chỉ đọc, kiểm tra quyền rồi dựng câu trả lời
có nguồn. Số liệu báo cáo không được gửi cho LLM và không do LLM tự viết lại.

## Luồng và kiến trúc

- `routes.py`: session, CSRF, membership/quota/idempotency; commit reservation trước
  transport và kiểm tra lại quyền trước khi trả lời.
- `service.py`: kiểm tra hội thoại, quota UTC 24 giờ và adapter nhận diện ý định.
- `domain.py`: schema đóng, kiểm tra ngày/tiền tệ, phép chiếu bảo vệ dữ liệu cá nhân.
- `tools.py`: gọi application service của API báo cáo với tenant do server xác định,
  giữ cùng quyền `reports.view`; chỉ lấy trường tổng hợp trong allowlist.
- `application.py`: ghép số liệu chính xác, đơn vị/kỳ, nguồn; mô tả xu hướng bằng
  Decimal khi có chuỗi ngày, không suy diễn nguyên nhân.
- `knowledge.py`: 10 chủ đề hướng dẫn có mã đoạn và phiên bản
  `pms-guide-2026-12-12-v1`; tra cứu theo chủ đề, chưa dùng embedding/RAG.
- `../ai/responses.py`: endpoint HTTPS cố định, strict JSON, `store:false`, không
  redirect, không tools, không tự retry và hard deadline 25 giây.

Trước provider chỉ gửi từ khóa trong từ điển cố định, tối đa ba ngày ISO hợp lệ
(ba ngày làm câu hỏi bị coi là mơ hồ) và mã tiền tệ. Tên, email, số điện thoại,
giấy tờ, raw prompt, lịch sử assistant và dữ liệu báo cáo không đi vào payload này.
Đây là trade-off có chủ đích: câu phức tạp không giữ được ý nghĩa phải hỏi lại.
Hội thoại chỉ xét câu hỏi cuối, không suy kỳ báo cáo từ câu trả lời cũ.

Ví dụ: `Doanh thu 2026-11-01 2026-12-01 VND`. Ngày cuối không bao gồm; kỳ tối đa
31 ngày; chỉ một đồng tiền. Không cộng nhiều tiền tệ. Công suất ở nguồn operations
là công suất **đã đặt**, với mẫu số khả năng phục vụ; không gọi đó là công suất
đã lưu trú. Thiếu dữ liệu/mẫu số thì thông báo chưa đủ căn cứ.

Chatbot không tạo/hủy booking, thu/hoàn tiền, sửa giá, chạy SQL hay xuất bản trang.
Chủ khách sạn/kế toán có quyền báo cáo mới xem được số liệu. Người chỉ có quyền
chat vẫn hỏi tài liệu nhưng không được cấp quyền báo cáo qua chatbot. Replay câu
trả lời cũng kiểm tra lại quyền nguồn sau khi đổi vai trò; tenant/actor/session
thay đổi làm UI xóa ngữ cảnh. Nội dung trả lời được render thành văn bản inert.

## Cấu hình

```dotenv
OPENAI_API_KEY=
OPENAI_CHAT_MODEL=
OPENAI_CHAT_DAILY_LIMIT=30
```

Chọn model mà project OpenAI của bạn được phép dùng và hỗ trợ strict Structured
Outputs. Không đặt API key trong biến `VITE_`. `OPENAI_API_KEY` và
`MARKETING_AI_API_KEY` có thể dùng làm fallback cho nhau; model của hai module
được cấu hình riêng. Thiếu key/model trả unavailable/503, không có câu trả lời AI giả.

Sau core migration: `python manage.py install-chatbot-schema`. Bảng request có
FORCE RLS theo tenant + actor. Raw prompt không được lưu; hash và đáp án được lưu
để chống ghi/gọi trùng. Chính sách lưu/xóa lịch sử cần được người vận hành chốt.

UI dừng chờ tối đa 30 giây và có liên kết tới báo cáo thông thường khi lỗi. Một
request đang chạy hoặc chưa rõ kết quả không tự tạo lần gọi provider trả phí mới.

Tra cứu tại chỗ không còn giới hạn ở các câu đếm cố định: `workspace_records.py`
chiếu các trường được phép của phòng, hạng phòng, giá ngày, dịch vụ, đặt phòng,
cấu hình, quỹ/chứng từ, buồng phòng và kho từ workspace đã tải. Giao diện tìm theo
từ khóa, số phòng, tầng hoặc trạng thái; giá cơ bản được ghi rõ, không coi là báo
giá cho một kỳ mới. Kết quả danh sách chỉ phản ánh dữ liệu đã tải, không tự cộng
tiền tệ hoặc suy ra tổng toàn hệ thống. Không có dữ liệu khớp thì đề xuất câu hỏi
cụ thể để người dùng chọn/sửa, không tự đổi kỳ báo cáo. Ngữ cảnh tại chỗ không đi
vào lịch sử gửi AI. Thay đổi feature/role làm đổi `accessVersion` và tạo hội thoại
mới, tránh giữ dữ liệu đã bị thu hồi quyền.

Phần phản hồi trên UI chỉ hiển thị thời gian lấy dữ liệu; nguồn/API, kỳ và tiền
tệ vẫn được giữ trong metadata để kiểm chứng. Các dòng nguồn trong câu trả lời
cache cũ được ẩn khi render; kỳ báo cáo trong nội dung trả lời vẫn được giữ.

## Kiểm chứng

Từ backend: `.venv/Scripts/python.exe scripts/run_unit_tests.py`.
Từ frontend: `npm run test:browser:install`, rồi `npm run test:browser`.
Xem `testing/README.md` và `testing/evaluation/` ở gốc repo. SQLite/mock không xác
minh PostgreSQL RLS, hiệu năng hoặc độ chính xác của model thật.

Tài liệu API: https://developers.openai.com/api/reference/resources/responses/methods/create
và https://developers.openai.com/api/docs/guides/structured-outputs.
