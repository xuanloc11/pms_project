# AI Landing Page Builder

Module dùng kiến trúc modular monolith hiện có: HTTP/RBAC ở `routes.py`, nghiệp vụ
ở `application.py`, job/provider ở `generation.py`, schema tài liệu ở `documents.py`,
kiểm tra dữ kiện ở `facts.py`, Jinja/CSS ở `rendering.py` và `templates/`, model và
installer bổ sung ở `models.py`/`schema.py`.

Ba mẫu có thứ tự khối và theme khác nhau: khách sạn, chiến dịch, nghỉ dưỡng. Tám loại
khối: hero, about, rooms, amenities, gallery, offers, faq, contact. Có thêm/xóa,
sắp xếp, bật/tắt, nội dung, ảnh tải lên, alt text, theme/màu chủ đạo, logo, SEO,
CTA điện thoại/email/HTTPS và preview máy tính/điện thoại.

Mỗi khối ngoài hero có thể thêm đồng thời `items` (0–12 thẻ, mỗi thẻ có `id`
duy nhất trong khối, `heading`, `body`, `imageUrl`, `imageAlt`) và `itemLayout`
(`style` là `columns` hoặc `grid`, `columns` là 2, 3 hoặc 4). AI giữ nguyên thẻ
theo ID khối. Có thể để trống tiêu đề thẻ khi lưu nháp.

## AI và thông tin kinh doanh

AI gọi OpenAI Responses API từ backend với JSON Schema strict và `store:false`.
Mô hình chỉ đề xuất tài liệu JSON; không nhận quyền thực thi HTML/JS/CSS hoặc tool.
Endpoint cố định; hard deadline 25 giây. Cả hàng đợi/giao diện kết thúc chờ sau
30 giây; kết quả transport chưa rõ không tự retry.

Hồ sơ thương hiệu là thông tin được chủ khách sạn xác nhận được phép công khai.
Bộ kiểm tra dữ kiện dùng quy tắc bảo thủ: body/SEO description phải trích nguyên
văn các đoạn thông tin được xác nhận hoặc nội dung nháp hiện có. Giá/tiện ích/
ưu đãi mới không có nguồn bị từ chối. Thông tin thiếu được đánh dấu `{{...}}` và
chặn bước duyệt. Tiêu đề, brand, CTA và ảnh giữ phạm vi an toàn đã cấu hình.
Điều này hạn chế khả năng viết lại tự do; người dùng vẫn có thể chỉnh thủ công
và chịu trách nhiệm xác nhận nội dung trước khi duyệt.

AI không tự áp dụng. Apply yêu cầu đúng base revision và không ghi đè bản nháp
đã thay đổi. Worker không giữ transaction/tenant lock trong lúc gọi provider.
Thiếu key/model vẫn dùng mẫu và sửa thủ công được.

```dotenv
MARKETING_ENABLED=true
MARKETING_PUBLIC_ORIGIN=http://localhost:5173
OPENAI_API_KEY=
MARKETING_AI_MODEL=
MARKETING_AI_API_KEY=
MARKETING_AI_DAILY_LIMIT=20
```

`MARKETING_AI_API_KEY` có thể để trống để dùng `OPENAI_API_KEY`. Model phải hỗ trợ
strict Structured Outputs. Chạy worker riêng:
`python manage.py process-marketing-jobs --watch`. Không có worker thì job hết hạn;
trang đang công khai và bản nháp đã lưu vẫn được giữ.

## Schema và xuất bản

Sau core migration chạy `python manage.py install-marketing-schema`. Installer
hiện dùng version **2**; nâng từ v1 thêm unique theo tenant. Nếu v1 có nhiều trang
công khai/tenant, installer dừng để bạn chọn trang giữ lại, không tự xóa dữ liệu.
Database dùng FORCE RLS cho bảng riêng; history/artifact/review/release là bất biến.
Xem `backend/database/local-test/` để tạo schema test mới có đủ core và AI.

Mỗi khách sạn có một landing page live. Publish trang khác chuyển projection hiện
hành, giữ lịch sử và làm URL cũ trả 404. Khóa tenant và unique constraint bảo vệ
điều kiện này. Mỗi lần publish phải trùng revision/artifact/manifest đã duyệt và
đủ năm mục checklist. Nội dung thiếu/khối trống đang hiển thị bị chặn. Sửa nháp
không sửa HTML live. Gỡ trang xóa projection, không xóa lịch sử. Restore cũng giữ
điều kiện một trang live. Khách sạn bị khóa trả 404 trước khi xét ETag.

Public URL: `/p/{siteSlug}/{pageSlug}`. Reverse proxy cần đưa `/api/*` và `/p/*`
về Flask trước SPA fallback. Vite local đã proxy cả hai. Preview/draft yêu cầu
quyền chủ khách sạn; quản trị SaaS không mặc nhiên có quyền khách sạn.

Ảnh JPEG/PNG/WebP được xử lý lại, bỏ metadata; review/public nhúng snapshot byte
đã xử lý. Logo cũng phải là ảnh tải lên trước duyệt. Không dùng SVG/script URL.
HTML người dùng là văn bản được escape; renderer và CSP chặn thực thi mã.

## Kiểm thử

Bộ unit/SQLite có kiểm tra CSRF, quyền/tenant, version, replay, lỗi AI, snapshot,
thay trang live và asset. Playwright chạy React + Flask thật với SQLite tạm thời
và provider giả lập; kiểm tra các mẫu trên hai tenant và 375/768/1366 px.
Các test này không phải bằng chứng RLS/concurrency PostgreSQL hay chất lượng
model thật. Bộ 20 mô tả đánh giá ba lượt nằm trong `testing/evaluation/` và chưa
được coi là nghiệm thu API thật.

## Quyền tính năng chung

Core migration `0048_ai_marketing_feature` bổ sung mã `AI_MARKETING_PAGES` vào
CHECK của feature controls/tenant overrides. Builder dùng resolver chung theo
tenant: global disable thắng, override còn hạn có hiệu lực, thuê bao bị chặn
không ghi được. Khi plan cũ chưa có flag, PRO được bật và FREE/custom bị tắt;
flag explicit của operator được giữ. Owner vẫn phải qua toàn bộ RBAC/CSRF.
