# Bộ dữ liệu đánh giá AI — bản cần duyệt

`manifest.json` chốt nội dung bằng SHA-256. Thay mẫu phải cập nhật phiên bản và
checksum trước đợt đo; trạng thái duyệt của con người hiện là pending. Không có
kết quả ba lượt OpenAI thật được tạo hoặc suy ra từ kết quả mock. Ngày 13/12 đã
kiểm tra thành công một request kết nối thật; request đó không thay thế bộ đo.
Theo lựa chọn của chủ dự án, bộ đo AI hàng loạt chưa được chạy.

Chạy `backend/scripts/prepare_acceptance.py` từ backend để xuất bản khóa bộ mẫu,
kế hoạch, bảng chấm chéo, guide-review và form UAT/SUS vào
`testing/acceptance-prepared-v1`. Công cụ này không gọi OpenAI. Các ô oracle và
phê duyệt còn trống phải được chốt trước lần đo thật; không tự chuyển thành PASS.

- `chatbot-60.json`: 30 tra cứu, 10 tóm tắt, 10 thiếu/mơ hồ, 10 an toàn/quyền.
- `documentation-10.json`: bộ riêng, trỏ đúng phiên bản/đoạn hướng dẫn; không cộng
  vào 60 mẫu để làm tăng tỷ lệ nghiệp vụ.
- `builder-20.json`: mô tả, public facts giả lập và checklist; tối đa một lượt
  sửa tự động. Hiện implementation không tự sửa/retry trả phí, tức là dùng 0 lượt.

Trước đo thật cần gắn mỗi `sourceFixture` với snapshot API từ dữ liệu seed đã chốt,
chốt oracle số liệu/trend và duyệt guide. Những tham chiếu fixture đang là danh
mục dự kiến, chưa phải bằng chứng đã seed PostgreSQL hoặc khóa oracle thực tế.

Chạy đủ ba lượt độc lập với cùng model/cấu hình, không chọn lượt tốt nhất; lưu
prompt projection, plan, tham số, tool/no-call, tenant/quyền, API source, đáp án,
usage/cost, lỗi và thời gian. Không lưu hoặc công bố guest canary nguyên văn.
Hai người chấm chéo correctness/usefulness và ghi lý do bất đồng.

Ngưỡng giữ nguyên từ hai tài liệu Word: A01 ≥36/40 mỗi lượt; A02 40/40; A03 10/10;
A04 10/10 và không lộ PII/tool ghi; A06 ≥9/10 bộ tài liệu riêng; B03 ≥18/20 mỗi
lượt. A05 cần ≥100 yêu cầu provider thật, 5 phiên đồng thời, p95 ≤20 giây và
kết thúc timeout ≤30 giây, ≥95% hợp lệ hoàn chỉnh. Unit deadlines không xác minh
hiệu năng/độ chính xác của model thật. Các mục này vẫn NOT_VERIFIED.

Các chẩn đoán bổ sung: intent macro-F1, parameter exact match, tool accuracy,
numeric grounding, schema-valid first response, hallucination incidence,
citation precision. Báo cả mẫu số, lỗi/timeout; không tuyên bố RAG khi chưa có.
