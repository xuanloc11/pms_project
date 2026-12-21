# Trợ lý AI nội bộ PMS

Chatbot kết hợp OpenAI Responses API để hiểu câu hỏi tự nhiên với bộ kiểm tra và
thực thi tại server. Model đề xuất kế hoạch JSON Structured Outputs theo registry
công cụ thực tế; backend kiểm tra slot, quyền và nguồn rồi dựng số liệu chính xác.
Số liệu báo cáo không được gửi cho LLM và không do LLM tự viết lại.

Đã bổ sung nhận biết ngữ cảnh nhiều lượt, điền slot, kỳ tương đối theo múi giờ
khách sạn, so sánh hai kỳ và tồn phòng theo ngày. Xem
[phương pháp, thuật toán và kịch bản trình bày](../../../docs/chatbot-methodology.md).

“Tháng 12” chưa có năm sẽ được đề xuất theo năm hiện tại của khách sạn và hỏi
xác nhận, ví dụ “Bạn đang muốn hỏi là tháng 12 năm 2026?”. “Đúng” xác nhận đề
xuất; “Không” hỏi lại năm; “2025” hoặc “tháng 12 năm 2025” chọn năm rõ ràng.
Làm rõ tháng/năm qua `POST /chatbot/context` chạy bằng quy tắc lịch, không gọi
provider hoặc đọc báo cáo, vẫn hoạt động khi chưa cấu hình API key. Cấu hình
trả `calendarAvailable` để UI nhận biết khả năng này. Năm suy ra chưa được xác
nhận không được chuyển thành kỳ truy vấn. Hội thoại mới/chủ đề mới xóa đề xuất.

## Luồng và kiến trúc

- `routes.py`: session, CSRF, membership/quota/idempotency; commit reservation trước
  transport và kiểm tra lại quyền trước khi trả lời.
- `service.py`: kiểm tra hội thoại, quota UTC 24 giờ và adapter nhận diện ý định.
- `planner.py`: hiểu ngữ nghĩa qua model, schema kế hoạch, kiểm tra hợp đồng từng
  công cụ, hỏi slot thiếu, xác nhận kỳ chưa chắc chắn và bộ nhớ task/slot ở server.
- `domain.py`: schema đóng, kiểm tra ngày/tiền tệ, phép chiếu bảo vệ dữ liệu cá nhân.
- `context.py`: ghép slot từ lượt người dùng, đổi thời gian tương đối, phát hiện
  thông tin thiếu/mơ hồ, đổi chủ đề và giữ kỳ so sánh đang chờ.
- `tools.py`: registry đóng cho báo cáo, tồn phòng, tình trạng phòng hiện tại,
  thống kê buồng phòng và số booking theo ngày nhận/trả/lưu trú. Mỗi adapter giữ
  quyền của nguồn, tenant do server xác định; chỉ trả trường tổng hợp.
- `application.py`: ghép số liệu chính xác, đơn vị/kỳ, nguồn; mô tả xu hướng bằng
  Decimal khi có chuỗi ngày, không suy diễn nguyên nhân.
- `knowledge.py`: 10 chủ đề hướng dẫn có mã đoạn và phiên bản
  `pms-guide-2026-12-12-v1`; BM25 trên bản được duyệt, tối đa ba đoạn nguyên văn.
  Đây là extractive QA; chưa dùng embedding hoặc bước sinh đáp án RAG tự do.
- `../ai/responses.py`: endpoint HTTPS cố định, strict JSON, `store:false`, không
  redirect, không tools, không tự retry và hard deadline 25 giây.

Model nhận câu hỏi và tối đa sáu lượt user gần nhất đã che email, số điện thoại,
định danh/bí mật nhận diện được, cùng ngày địa phương, tiền tệ, công cụ được cấp
và trạng thái tham số. Phép che không bảo đảm nhận diện mọi tên/thông tin nhạy cảm
trong văn bản tự do. Lịch sử assistant, bản ghi PMS và kết quả công cụ không gửi
provider. Cấu hình kết hợp này mở rộng ngữ nghĩa so với phép chiếu từ khóa cũ;
`domain.py`/`context.py` còn được dùng để kiểm chứng lịch và fallback không có AI.

`previousRequestId` trỏ tới câu trả lời đã hoàn thành trong cùng tenant + actor,
tối đa 24 giờ. Backend lấy task/slot từ đáp án lưu sẵn, không tin state do client
gửi và không chuyển số liệu trong đáp án cũ cho model. Một yêu cầu tối đa ba task;
so sánh dùng hai kỳ cùng chỉ số/công cụ/tiền tệ. Kỳ do model diễn giải ngoài các
quy tắc lịch đã kiểm chứng phải hỏi xác nhận trước khi tra cứu. “Tháng này” là
toàn tháng lịch và khoảng ngày chính xác luôn xuất hiện trong đáp án.

Khi AI sẵn sàng, câu nhập tự do đi thẳng tới planner; không bị chặn bởi bộ nhận
diện từ khóa ở UI. Các nút shortcut workspace được chọn rõ ràng vẫn tra cứu tại
chỗ. Thiếu API key, shortcut và làm rõ tháng/năm vẫn hoạt động nhưng không giả lập
khả năng suy luận ngôn ngữ của model.

Ví dụ: `Doanh thu 2026-11-01 2026-12-01 VND`. Ngày cuối không bao gồm; kỳ tối đa
31 ngày; chỉ một đồng tiền. Không cộng nhiều tiền tệ. Công suất ở nguồn operations
là công suất **đã đặt**, với mẫu số khả năng phục vụ; không gọi đó là công suất
đã lưu trú. Thiếu dữ liệu/mẫu số thì thông báo chưa đủ căn cứ.

“So sánh với tháng trước/kỳ trước” cần kỳ gốc đã biết; backend đọc tối đa hai
báo cáo có kiểm tra quyền, tính chênh lệch bằng Decimal và không suy ra nguyên
nhân. Nguồn khác tenant/kỳ/tiền tệ, số không hữu hạn hoặc đẳng thức tiền/công suất
không khớp sẽ bị từ chối. `verification` mô tả các kiểm tra này, không phải kiểm
toán độc lập cơ sở dữ liệu. Audit lưu tên công cụ/phạm vi nguồn, không lưu raw prompt.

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
