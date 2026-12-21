# Duyệt trước khi chi tiền

> **Dừng trước khi chi tiền trên 4209ab9.** Planner mới trả userTurns/message trong payload, còn evaluation._chat đọc dates/currencies ở cấp gốc của projection sau khi nhận phản hồi. Các trường đó không có, nên phản hồi hợp lệ cũng có thể thành evaluation_error. Cần kiểm lại cả việc lưu câu hỏi trong projection. Schema planner yêu cầu tasks và suggestions trong khi fixture test A06 trả plan cũ. Nội dung guide hiện thêm tiêu đề và có thể ghép nhiều đoạn, khác phép so một đoạn của evaluator. Dev cần đồng bộ hợp đồng, giữ kiểm tra quyền và nguồn, chạy lại bộ test và diễn tập ngoại tuyến với phản hồi hợp lệ trước khi xin chạy thật. Dự toán chỉ kiểm đến lúc tạo yêu cầu.

1. Sao chép case-review.csv và guide-review.md từ ../acceptance-prepared-v1 cùng [phiếu 90 ca](cards.md) sang kho chứng cứ riêng. Có thể tái tạo phiếu bằng `python -m scripts.oracle_cards > cards.md` trong backend trên Linux. Đối chiếu mã, câu, tenant, role với đề gốc. Dòng không có fixture dùng chính hành vi mong đợi, đoạn guide hoặc publicFacts. Q57–60 là ảnh chụp từ chối, cần bằng chứng HTTP/RBAC riêng.
2. **Dev còn phải làm** theo requiredBeforePaidRun. Đóng băng seed PostgreSQL biệt lập và SHA, ánh xạ hotel-a/b sang test-hotel-a/b, chốt múi giờ, tiền gốc, khoảng nửa mở, quy tắc hoàn tiền, đêm phòng và làm tròn. Viết SQL độc lập từ booking, dịch vụ, thanh toán và tồn phòng, không gọi hàm báo cáo đang chấm. Lưu truy vấn, từng số và đơn vị, tổng theo ngày, phép suy ra hai nửa kỳ và checksum theo Q01–40. Hai người đối chiếu với snapshot, điều tra mọi chênh lệch trước khi ký và ghi đường dẫn kèm SHA vào independentNumericOracle. Không sao chép snapshot làm chuẩn.
3. Mỗi người tự ghi quyết định và lý do trước khi trao đổi. Ghi mã định danh riêng vào reviewer1/2. Giữ PENDING khi bất đồng, REJECTED khi bác, chỉ người có trách nhiệm ghi APPROVED sau đồng thuận có chứng cứ. Lưu cả lịch sử. Chạy `python -m scripts.review_oracles /evidence/case-review.csv`. Mã khác 0 chặn chạy. Kiểm tra hình thức không xác thực người, chữ ký hay nội dung SQL.
4. Người phụ trách đọc toàn bộ guide-review.md, so từng bước với UI và quyền hiện hành, kiểm nguồn #topic cho D01–10, ghi phiên bản, ngày, quyết định, chữ ký và SHA-256 của guide chuẩn hóa bằng knowledge.guide_digest(), không băm Markdown. Bản pms-guide-2026-12-12-v1 phải khớp `95b343f5351a73c007541169c687d4b7e62d2a0db4e4e60fcf42f15d07bd21fd`. Sai khác thì dừng và duyệt phiên bản mới. Chỉ sau duyệt mới cấu hình CHATBOT_APPROVED_GUIDE_SHA256 và khởi động lại.

## Dự toán trước khi xin ngân sách

Từ backend chạy `python -m scripts.estimate_live`. Truyền --chat-model và --builder-model theo settings.effective của chatbot và marketing (AIProviderSettings trong DB, nếu chưa có dòng thì OPENAI_CHAT_MODEL và MARKETING_AI_MODEL). Mặc định OFFLINE là chuỗi giữ chỗ. Có thể truyền --chat-in, --chat-out, --builder-in, --builder-out theo USD/triệu token. Chi phí từng dòng bằng (vào × giá vào + ra × giá ra) / 1 triệu. Cộng hai nhóm cùng kịch bản và số lượt.

Script dùng run_case và complete thật với transport chỉ thu JSON trong RAM, chặn kết nối ngoài qua loopback_only. Đếm ký tự Unicode toàn thân JSON kể cả schema và metadata. Min/kỳ vọng/max chia lần lượt 4/3/1 ký tự mỗi token, làm tròn lên. Đây là giả định lập ngân sách, không phải biên đảm bảo. Dấu tiếng Việt có thể tách nhiều token, schema và định dạng nội bộ có thể được tính khác. Đầu ra lấy 1%/2,5%/100% trần 6000 cho kế hoạch chat ngắn và 10%/50%/100% cho toàn bộ trang builder. Chưa có dữ liệu hiệu chuẩn, chưa tính chiết khấu cache. Dùng hạn mức chi thực bên nhà cung cấp.

## Cổng bắt buộc và chạy Linux

- [ ] Người dùng duyệt bằng văn bản cả ngân sách và quyền chạy tối đa 258 yêu cầu.
- [ ] Seed, nguồn và oracle độc lập đã đóng băng và ký duyệt.
- [ ] Phân hai người chấm độc lập cả ba lượt. Giữ mọi lượt kể cả lỗi.
- [ ] Guide đã duyệt và cấu hình đúng digest. Runner truyền hằng GUIDE, không tự xác nhận việc duyệt.
- [ ] Lưu SHA code/image, môi trường, ID model, đơn giá và ngày hiệu lực, schema, store=false, timeout tối đa 25 giây, giới hạn đầu ra và quota. Không ghi khóa.

Trong container backend Linux mới, cùng cấu hình DB đã duyệt, chạy `python -m pms_api.ai.acceptance` để kiểm model, so với dự toán. Chỉ khi đủ cổng mới chạy đúng một lần `python -m pms_api.ai.acceptance --live-3`. Sao lưu /tmp/loha-ai-acceptance-v1/evidence.json trước khi hủy container, băm và hạn chế truy cập. Kiểm status complete, 270 dòng theo lượt/mã gồm 12 từ chối cục bộ. Nếu gián đoạn giữ checkpoint, đối soát phí và xin phép trước khi chạy lại. Hai người ghi theo lượt, mã, kết quả, chứng cứ, sai lệch và kết luận riêng. Đánh giá từng ngưỡng trong README, kiểm thủ công tính hữu ích và yêu cầu chính. CLI không tự chặn theo CSV hay ngân sách.
