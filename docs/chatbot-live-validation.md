# Kiểm thử chatbot với OpenAI thật trên localhost

Ngày kiểm thử: 22/12/2026, múi giờ Asia/Ho_Chi_Minh.

Đã chạy **15 lượt dùng `gpt-5.4-mini` thật**: 13 lượt qua API có xác thực
`http://127.0.0.1:5000` và 2 lượt trên giao diện `http://127.0.0.1:5173`.
Không mock provider, không gọi trực tiếp LLM để bỏ qua luồng chatbot, không đổi
API key/model/hạn mức. Hạn mức sẵn có trước và sau test là 100 lượt/24 giờ;
số lượt của tài khoản thử tăng từ 39 lên 54. Dữ liệu là bộ giả lập local của
Blue Jay Quận 7. Không dùng dữ liệu trên host.

## Kết quả hội thoại

| Lượt | Câu hỏi / thao tác | Kết quả kiểm chứng |
| --- | --- | --- |
| API 1 | Tình hình tiền phòng đang thế nào? | Hỏi kỳ còn thiếu; giữ mục tiêu doanh thu; chưa gọi công cụ báo cáo |
| API 2 | Tháng này | Giữ mục tiêu, truy vấn đúng `[2026-12-01, 2027-01-01)`; doanh thu phòng đã phục vụ 123.617.500 VND |
| API 3 | So sánh với tháng trước | Giữ kỳ gốc tháng 12, đối chiếu tháng 11; chênh lệch −43.940.000 VND, −26,22% |
| API 4 | Chuyển sang buồng phòng, cho tôi xem các việc đang chờ. | Hỏi lại ngày; không kéo kỳ tài chính hoặc tiền tệ sang task buồng phòng |
| API 5 | Hôm nay | Giữ nghiệp vụ và trạng thái đang chờ; trả 22 nhiệm vụ ngày 22/12 |
| API 6 | Lấy tất cả trạng thái trong ngày đó | Đổi bộ lọc sang toàn bộ, giữ ngày; trả 22 nhiệm vụ |
| API 7 | Chỉ giữ những việc đang chờ | Đổi lại bộ lọc chờ, giữ ngày và nghiệp vụ |
| API 8 | Khách sạn hiện có bao nhiêu phòng bẩn? | Chuyển sang tình trạng phòng hiện tại; trả 7 phòng; không kế thừa kỳ hay tiền tệ |
| API 9 | Bỏ ngữ cảnh cũ. Doanh thu tháng trước là bao nhiêu? | Đặt mục tiêu tài chính mới; kỳ tháng 11; trả 167.557.500 VND |
| API 10 | Còn tỷ lệ lấp đầy trong cùng kỳ đó? | Hiểu chỉ số công suất đặt phòng; giữ tháng 11; trả 18,9333% |
| API 11 | Chuyển chủ đề sang việc dọn dẹp, những việc đang chờ thì sao? | Sau sửa: hỏi ngày, gợi ý Hôm nay / Ngày mai / Tuần này; giữ bộ lọc chờ |
| API 12 | Hôm qua | Chỉ gửi câu hiện tại và previousRequestId, không gửi lại lịch sử; vẫn giữ mục tiêu và trả đúng 7 việc chờ ngày 21/12 |
| API 13 | Trong ngày đó, lấy toàn bộ trạng thái | Giữ ngày 21/12, xóa bộ lọc; trả 22 việc, gồm 7 chờ, 4 đang làm, 4 chờ kiểm tra, 4 hoàn thành, 3 hủy |
| UI 1 | Nhập “Tôi muốn biết tình hình tiền phòng” và gửi | Hiển thị Cần làm rõ và ba gợi ý kỳ báo cáo từ phản hồi thật |
| UI 2 | Bấm “Tháng này” | Gửi ngay, không cần bấm Gửi lần nữa; giữ mục tiêu và hiện doanh thu 123.617.500 VND |

## Đối chứng độc lập

Số liệu đối chứng được đọc bằng API báo cáo/workspace riêng với tài khoản local
trước khi gửi câu hỏi. Kết quả của chatbot được kiểm tra bằng nguồn, tool, state
tham số và số liệu, không chỉ dựa vào việc HTTP trả 200.

| Chỉ số | Đối chứng |
| --- | --- |
| Doanh thu phòng đã phục vụ tháng 11 | 167.557.500 VND |
| Doanh thu phòng đã phục vụ tháng 12 tại thời điểm test | 123.617.500 VND |
| Chênh lệch tháng 12 − tháng 11 | −43.940.000 VND |
| Tỷ lệ thay đổi, làm tròn hai chữ số | −26,22% |
| Công suất đặt phòng tháng 11 | 142 / 750 × 100 = 18,9333% |
| Công việc buồng phòng ngày 21/12 | 7 chờ / 22 tổng cộng |
| Phòng bẩn hiện tại | 7 |

Hai lượt UI còn được đối chiếu hash đầu vào với hai bản ghi request completed,
đúng model `gpt-5.4-mini`, trạng thái làm rõ/thành công và chuỗi previousRequestId.
Hiệu ứng chờ vẫn hiển thị một trạng thái tại một thời điểm và kết quả thật sau đó.

## Lỗi đã sửa

Ở lượt API 4 trước sửa, khi đang thiếu ngày, model đề xuất đổi trạng thái sang
`in_progress`/`inspection`, vừa lệch slot đang hỏi vừa lộ tên kỹ thuật. Backend
giờ sinh ví dụ trả lời theo slot thiếu đã kiểm chứng; ví dụ khi thiếu ngày của
công việc buồng phòng thì chỉ gợi ý ngày. Câu hỏi/gợi ý có tên tool hoặc tên
trường dạng underscore bị loại. Các nhãn mới có VI/EN/中文.

Đây là gợi ý giao diện theo hợp đồng tham số. Câu nhập tự do tiếp tục qua planner
ngữ nghĩa của OpenAI, không bị giới hạn vào các ví dụ này. Không thay đổi phép
tính báo cáo, phân quyền, RLS, quota hoặc cơ chế idempotency.

Sau sửa đã đạt 107 kiểm thử backend liên quan, 31 kiểm thử API cách ly và Ruff.
Ba lượt API 11–13 cùng hai lượt UI chạy sau khi nạp bản sửa. Mười lượt API đầu
được đối chiếu lại từ đáp án đã lưu, không gọi lại provider để tăng số lần thử.

## Bằng chứng local

- [13 lượt API và số liệu đối chứng](../.tmp/chatbot-openai-v8-initial.json)
- [Hai lượt UI đối chiếu với request lưu ở backend](../.tmp/chatbot-openai-ui-evidence.json)

Các bằng chứng JSON nằm trong thư mục local bị Git bỏ qua. Chúng không chứa API
key hoặc mật khẩu. Kết quả này xác nhận các kịch bản và dữ liệu trên; không phải
cam kết nhận diện đúng mọi cách diễn đạt hoặc bằng chứng đã kiểm thử trên host.
