# Thiết kế AI Marketing Page Builder cho từng khách sạn

Ngày: 15/11/2026 · Trạng thái: thiết kế ban đầu; đã tích hợp mã builder frontend/backend vào checkout. Chi tiết phạm vi hiện thực, cách cấu hình và giới hạn kiểm chứng nằm trong `backend/pms_api/marketing/README.md`. Chưa chạy migration hoặc xuất bản trang thật.

## 1. Kết quả cần đạt và phạm vi

Theo xác nhận của người dùng, module phục vụ **trang marketing của từng khách sạn**. Chủ khách sạn chọn prompt mẫu hoặc nhập yêu cầu riêng, nhận bản nháp AI, chỉnh nội dung/bố cục, xem trước và duyệt đúng phiên bản trước khi xuất bản.

Luồng chính: **Chọn mẫu / nhập prompt → Tạo bản nháp → Chỉnh sửa → Xem trước → Duyệt → Xuất bản**. Trang đang công khai tiếp tục dùng phiên bản cũ trong lúc bản mới được chỉnh sửa.

MVP gồm: trang giới thiệu khách sạn và landing page chiến dịch; thư viện prompt; tạo toàn trang hoặc viết lại một khối; chỉnh thủ công; ảnh khách sạn tải lên; desktop/mobile preview; review; lịch sử; xuất bản/gỡ trang/khôi phục bản đã duyệt. Nút CTA dẫn tới gọi điện, email hoặc địa chỉ đặt phòng HTTPS được chủ khách sạn cấu hình.

Giả định sản phẩm: chủ khách sạn có thể tự duyệt và tự xuất bản theo hai thao tác riêng; chưa bắt buộc hai người khác nhau. MVP không có role mới. Tên miền riêng, hẹn giờ, form thu lead, thanh toán, A/B testing, sinh ảnh AI và booking engine nằm ở giai đoạn sau. Nhà cung cấp AI, hạn mức và nơi lưu ảnh phải được chốt khi triển khai; không ảnh hưởng luồng review.

## 2. Hiện trạng đã đối chiếu trong repository

| File/thư mục đã có | Điều quan sát được và điểm tích hợp |
| --- | --- |
| `frontend/src/app/App.jsx` | Có nhánh marketing `/`, PMS `/id`, quản trị `/manager`; thêm nhánh quản lý builder dưới `/id`. |
| `frontend/src/apps/pms/components/Sidebar.jsx` | Menu PMS hiện có; bổ sung nhóm Marketing. |
| `frontend/src/apps/pms/data/access.js` | Chứa `routePolicy` và danh mục feature; cần policy riêng cho marketing, tránh rơi về quyền dashboard. |
| `frontend/src/apps/pms/data/api.js` | Có `CORE_ROLES`, `ACTION_FEATURES`, kiểm tra quyền/thuê bao; cần đồng bộ action mới với backend. |
| `frontend/src/shared/drafts/DraftGuardProvider.jsx` | Có cơ chế chặn rời trang khi còn thay đổi chưa lưu. |
| `frontend/src/shared/i18n/` | Dùng cho nhãn giao diện builder; ngôn ngữ của trang do khách sạn chọn riêng. |
| `frontend/src/apps/marketing/layouts/MarketingLayout.jsx` | Là website giới thiệu Loha PMS; không dùng header/footer Loha cho trang của khách sạn. |
| `backend/pms_api/__init__.py` | App factory đăng ký blueprint, SQLAlchemy và migration. |
| `backend/pms_api/security.py` | Có xác thực cookie, CSRF, `require_tenant`, `require_system`, `audit`; quyền hệ thống không mặc nhiên cho phép truy cập PMS. |
| `backend/pms_api/core_models.py` | Có Tenant, TenantUser, AuditLog; role khách sạn gồm HOTEL_OWNER, FRONT_DESK, HOUSEKEEPING, ACCOUNTANT. |
| `backend/pms_api/rls.py` | Có helper RLS, `pms_scope`; policy lịch sử `protect_table` có SYSTEM bypass nên không sao chép nguyên policy đó cho bảng marketing. |
| `backend/pms_api/model_registry.py`, `config.py`, `commands.py` | Các điểm đăng ký model, cấu hình và worker command. |
| `backend/pms_api/catalog/models.py` | RoomType có tên, giá cơ bản, sức chứa; chưa đủ hồ sơ marketing như ảnh, tiện ích, địa chỉ công khai. |
| `backend/tests/`, `frontend/src/app/App.test.js` | Vị trí theo convention cho kiểm thử backend và route frontend. |

Checkout hiện chưa đầy đủ: app factory/model registry đang tham chiếu một số module chưa có trên đĩa và thư mục `backend/migrations/` chưa tồn tại. `frontend/node_modules/` cũng chưa có. Đây là điều kiện tích hợp cần xử lý trước khi chạy toàn hệ thống, không phải phần builder đã được kiểm chứng. Không thấy hạ tầng AI/job queue có thể tái sử dụng trong những file cấu hình/dependency đã kiểm tra. Các đường dẫn mới dưới đây đều là **đề xuất**, chưa tồn tại.

## 3. Nguyên tắc chung

1. **AI tạo tài liệu có cấu trúc.** Kết quả chỉ gồm dữ liệu JSON theo schema, các khối và biến thể nằm trong danh mục cho phép. Backend kiểm tra lại mọi kết quả; không nhận JavaScript, HTML tùy ý hay CSS do prompt cung cấp.
2. **Một bộ dựng trang cho preview và public.** React quản lý trình biên tập; Flask dựng HTML từ JSON bằng Jinja có autoescape. Preview và bản xuất bản dùng cùng renderer/version, tránh phải vận hành thêm một server React SSR ở MVP.
3. **Bản nháp độc lập bản công khai.** Lưu, tạo lại bằng AI hay đổi thương hiệu chỉ tạo revision mới. Public chỉ đọc con trỏ release đã xuất bản.
4. **Duyệt theo phiên bản.** Approval gắn revision, checksum tài liệu và manifest dựng trang. Sửa nội dung, SEO, CTA, ảnh hoặc theme tạo revision mới và cần duyệt lại.
5. **Dữ liệu đúng khách sạn.** Không gửi thông tin khách lưu trú, đặt phòng, doanh thu hay bí mật vận hành tới AI. Quản trị SaaS không có quyền sửa trang khách sạn chỉ nhờ global role.
6. **Thông tin marketing phải được xác nhận.** AI không tự bổ sung sao xếp hạng, số đánh giá, giá phòng, ưu đãi, khoảng cách hay tiện ích không có trong hồ sơ. Thiếu dữ liệu dùng trường cần bổ sung. Kiểm tra tự động không bảo đảm phát hiện mọi nội dung AI suy diễn; chủ khách sạn xác nhận tính đúng trước khi duyệt.
7. **Tối ưu đọc và chuyển đổi.** Một CTA chính, phân cấp tiêu đề rõ, thứ tự section có mục đích, ảnh có alt text, hỗ trợ bàn phím, focus rõ, cỡ chữ dễ đọc và bố cục responsive. Dùng design token thay vì cho nhập CSS tự do.

JSON Schema cho phép yêu cầu trường bắt buộc và chặn thuộc tính ngoài danh mục; renderer dùng dữ liệu đã kiểm tra. React cảnh báo nguy cơ XSS khi chèn HTML không đáng tin cậy. Cơ sở lựa chọn: [JSON Schema object](https://json-schema.org/understanding-json-schema/reference/object), [React: dangerouslySetInnerHTML](https://react.dev/reference/react-dom/components/common#dangerously-setting-the-inner-html).

## 4. Module chức năng

| Module | Trách nhiệm |
| --- | --- |
| Quản lý trang | Danh sách, tìm theo tên, tạo trang, nhân bản, trạng thái draft/review/live, URL và phiên bản công khai. |
| Hồ sơ thương hiệu | Tên công khai, mô tả, địa chỉ, liên hệ công khai, logo, màu, ảnh, tiện ích và URL đặt phòng do chủ khách sạn xác nhận. |
| Thư viện prompt | Mẫu có version, biến bắt buộc, mục tiêu, ngôn ngữ và danh sách section đề nghị; sửa prompt trước khi gửi. |
| AI orchestration | Ghép prompt + facts cho phép + schema; gọi provider ở backend; theo dõi job, quota, lỗi và kết quả đề xuất. |
| Trình biên tập | Đổi nội dung/ảnh, thêm/xóa/ẩn/di chuyển section, đổi biến thể, undo chưa lưu, lưu revision, viết lại section. |
| Preview | Hiển thị trang thật ở kích thước desktop/mobile, đường dẫn nội bộ cần đăng nhập, không tạo URL public cho draft. |
| Review | Checklist, ghi chú yêu cầu sửa, so sánh với bản đang live, duyệt revision cụ thể. |
| Publication | Kiểm tra lại quyền/phiên bản, đổi con trỏ release nguyên tử, gỡ trang, khôi phục release đã duyệt, audit. |

## 5. Layout và điều hướng

### Menu và route đề xuất

- `Marketing → Trang giới thiệu`: `/id/marketing/pages`.
- Tạo mới: `/id/marketing/pages/new`.
- Chỉnh sửa: `/id/marketing/pages/:pageId/edit`.
- Review revision: `/id/marketing/pages/:pageId/review/:revisionId`.
- Hồ sơ thương hiệu: `/id/marketing/brand`.
- Public: `/p/:siteSlug/:pageSlug`; siteSlug được cấp duy nhất và cố định ở MVP. Không chiếm các route `/`, `/pricing`, `/blog` của Loha.

### Màn hình tạo trang

Header hiển thị khách sạn đang thao tác. Hai lối bắt đầu: **Dùng prompt mẫu** và **Viết yêu cầu riêng**. Mẫu mở sẵn một prompt có thể sửa, không khóa người dùng vào mẫu.

Cột nội dung gồm mục tiêu trang, đối tượng, ngôn ngữ, prompt, CTA và các facts sẽ được dùng. Cột còn lại hiển thị cấu trúc section dự kiến. Nút **Tạo bản nháp** hiển thị trạng thái chờ/đang tạo; chưa có nội dung thì không hiện nút xuất bản khả dụng.

### Màn hình builder — desktop

```text
Marketing / Tên trang         Khách sạn đang chọn         Bản nháp v7
                                     Lưu bản nháp | Xem trước & duyệt
─────────────────────────────────────────────────────────────────────
Trái ~260px             Giữa co giãn                 Phải ~300px
Prompt / Bố cục          Preview của trang            Thuộc tính
Mẫu + prompt sửa được   Desktop / Điện thoại         Nội dung khối
Tạo bằng AI              Hero                         Ảnh / Alt text
Danh sách section       Hạng phòng                   CTA / Theme
Di chuyển / thêm khối   Tiện ích / Thư viện ảnh       SEO (tab cấp trang)
                        FAQ / Liên hệ                Viết lại khối bằng AI
─────────────────────────────────────────────────────────────────────
Đã lưu v7 · Trang công khai vẫn ở v5          Lịch sử phiên bản
```

- Chọn section trong outline hoặc preview sẽ mở thuộc tính tương ứng. Chỉ có một vùng thuộc tính đang mở.
- AI trả về **đề xuất** kèm so sánh trước/sau và nút **Áp dụng**; không tự ghi đè nội dung đã sửa.
- Ngoài kéo thả có nút Lên/Xuống để sử dụng bàn phím. Có cảnh báo thay đổi chưa lưu và xử lý xung đột giữa hai tab.
- Preview chỉ là khung nhìn; CTA ở chế độ biên tập không thực hiện gọi/đặt phòng. Review có kiểm tra riêng địa chỉ CTA.
- Dưới 1200px đưa thuộc tính vào drawer; dưới 768px chuyển thành tab **Yêu cầu / Bố cục / Chỉnh sửa / Xem trước**. Thanh thao tác được wrap, không thu nhỏ toàn bộ desktop canvas để giả responsive.

### Màn hình review

Ẩn công cụ biên tập để tập trung đọc trang. Có desktop/mobile, mã revision và thay đổi so với bản live. Checklist: thông tin khách sạn; CTA; ảnh/quyền sử dụng; mobile; SEO; không còn dữ liệu chờ bổ sung. Máy kiểm tra cấu trúc/URL/asset; chủ khách sạn xác nhận nội dung thực tế và chất lượng trình bày.

Hai hành động: **Yêu cầu chỉnh sửa** kèm ghi chú; **Duyệt phiên bản vN**. Sau khi duyệt, hiện **Xuất bản vN** cùng URL đích và bản đang live. Bước xuất bản xác nhận đúng trang/URL/revision; không gọi AI lại. Nút bị vô hiệu nếu revision đã cũ hoặc còn lỗi chặn.

### Layout trang marketing công khai

1. Header: logo khách sạn, liên kết tới section, CTA chính.
2. Hero: tên/định vị, thông điệp, ảnh thật, CTA.
3. Giới thiệu và điểm nổi bật đã xác minh.
4. Hạng phòng: ảnh, mô tả, sức chứa nếu có nguồn; CTA tới đặt phòng/liên hệ.
5. Tiện ích; thư viện ảnh.
6. Ưu đãi tùy chọn: điều kiện và thời gian rõ ràng; MVP ưu tiên không đưa nội dung hết hạn tự động vào trang.
7. FAQ; địa chỉ và liên hệ.
8. Footer: tên khách sạn, thông tin công khai và liên kết chính sách nếu có.

Các section có thể ẩn/đổi thứ tự; giữ một h1, anchor duy nhất và CTA có nhãn rõ. Không tự tạo review giả, số liệu xã hội hoặc hạng sao. Nếu dùng ảnh minh họa thì ghi nhận là minh họa trong review; MVP dùng ảnh khách sạn cung cấp.

## 6. Prompt mẫu và cách xử lý

### Mẫu A — Giới thiệu khách sạn

> Tạo trang giới thiệu cho {{hotel_name}} tại {{location}}, dành cho {{audience}}. Giọng văn {{tone}}, ngôn ngữ {{language}}. Làm nổi bật {{verified_benefits}}. Bố cục gồm Hero, Giới thiệu, Hạng phòng, Tiện ích, Thư viện ảnh, FAQ và Liên hệ. CTA chính: {{cta_label}}, dẫn tới {{booking_url_or_contact}}. Chỉ sử dụng hồ sơ và ảnh đã xác nhận. Thông tin thiếu phải đưa vào danh sách cần bổ sung, không tự tạo giá, xếp hạng hoặc đánh giá khách hàng.

### Mẫu B — Landing page chiến dịch

> Tạo landing page cho chiến dịch {{campaign_name}} của {{hotel_name}}, hướng tới {{audience}}. Dùng thông điệp {{message}} và thông tin đã xác minh: {{campaign_facts}}. CTA: {{cta_label}}. Nếu có ưu đãi, cần đủ điều kiện áp dụng, giá/giá trị và thời hạn do khách sạn cung cấp. Đánh dấu các trường còn thiếu để người dùng bổ sung trước khi xuất bản.

### Mẫu C — Viết lại một khối

> Viết lại khối {{section_id}} theo hướng {{instruction}}. Giữ nguyên facts, ảnh, liên kết, điều kiện và các khối khác. Trả về đề xuất để tôi so sánh trước khi áp dụng.

### Prompt tự nhập

> Tôi muốn trang cho khách sạn phong cách tối giản, tông xanh, tập trung khách đi công tác. Đặt hạng phòng trước tiện ích, nội dung ngắn, nút chính là Gọi đặt phòng. Dùng thông tin trong hồ sơ của khách sạn.

Prompt người dùng luôn là input không đáng tin cậy, không có quyền thay đổi tenant, bỏ review hay yêu cầu công cụ truy vấn dữ liệu. Backend quyết định tenant, facts được đọc, schema và danh sách công cụ; AI không được truy cập DB, shell, URL bất kỳ hoặc publish. Giới hạn đề xuất MVP: prompt 4.000 ký tự, tối đa 20 section; điều chỉnh qua cấu hình và đo chi phí trước rollout.

## 7. Dữ liệu trang và rendering

Ví dụ tối thiểu của PageDocument (ID chỉ minh họa):

```json
{
  "schemaVersion": 1,
  "locale": "vi",
  "slug": "gioi-thieu",
  "seo": {
    "title": "An Nhiên Hotel — Giới thiệu",
    "description": "Thông tin và cách liên hệ An Nhiên Hotel."
  },
  "brand": {"name": "An Nhiên Hotel", "theme": "calm-blue", "logoAssetId": null},
  "sections": [
    {
      "id": "hero-main",
      "type": "hero",
      "variant": "split",
      "props": {
        "heading": "Chào mừng đến An Nhiên Hotel",
        "body": "Khám phá không gian và liên hệ để được tư vấn kỳ lưu trú.",
        "imageAssetId": "asset-hotel-01",
        "imageAlt": "Sảnh An Nhiên Hotel",
        "cta": {"label": "Liên hệ đặt phòng", "kind": "section", "target": "contact-main"}
      }
    },
    {
      "id": "contact-main",
      "type": "contact",
      "variant": "simple",
      "props": {"heading": "Liên hệ khách sạn", "body": "Thông tin liên hệ do khách sạn cung cấp."}
    }
  ]
}
```

Schema theo từng section, giới hạn độ dài, section ID duy nhất, danh mục theme/variant cố định, `additionalProperties: false` ở các object đóng. Server xác minh asset thuộc tenant, anchor tồn tại, CTA hợp lệ, cấu trúc heading và placeholder. `schemaVersion` khác phiên bản hỗ trợ trả lỗi rõ, không tự bỏ trường.

Pipeline: **JSON hợp lệ → giải quyết asset/facts → manifest bất biến → render HTML → preview artifact → approval → publication**. Manifest gồm toàn bộ nội dung hiển thị, SEO, public URL, theme, checksum ảnh/CSS, renderer version và checksum HTML. Thay đổi hồ sơ thương hiệu không âm thầm cập nhật trang live: người dùng chọn cập nhật vào revision mới.

Flask/Jinja renderer đặt tại module mới; preview dùng chính artifact sẽ publish. Template bật autoescape, không dùng `safe` cho dữ liệu prompt; CSS giao diện public được scope riêng, không tải PMS shell. HTML public có sẵn nội dung, title, meta description, canonical và OG từ snapshot, không chỉ trả SPA trống. Asset/render version đã xuất bản phải được giữ để rollback cho kết quả giống bản cũ.

## 8. Schema database đề xuất

Tất cả bảng nghiệp vụ mới đều có `tenant_id NOT NULL`, timestamp UTC và composite FK kiểm tra cùng tenant. Prompt mẫu mặc định là file có version trong code, chưa cần bảng quản trị mẫu.

| Bảng mới | Trường và ràng buộc chính |
| --- | --- |
| `marketing_sites` | id, tenant_id unique, public_slug unique/cố định, brand_profile JSONB, lock_version. Một site/khách sạn ở MVP. |
| `marketing_pages` | id, tenant_id, site_id, name, working_revision_id, published_release_id nullable, published_slug nullable, lock_version. Unique site_id + published_slug khi có slug. |
| `marketing_revisions` | id, tenant_id, page_id, number, parent_id, document JSONB, content_hash, created_by, source, template_version. Nội dung append-only; unique page_id + number. |
| `marketing_render_artifacts` | id, tenant_id, page_id, revision_id, manifest JSONB, manifest_hash, artifact_html/artifact_ref, artifact_hash, renderer_version. Snapshot preview bất biến, được tạo trước approval và giữ nguyên khi publish. |
| `marketing_reviews` | id, tenant_id, page_id, revision_id, artifact_id, manifest_hash, decision, checklist JSONB, note, actor_id. Quyết định append-only; trạng thái review được suy ra từ quyết định và revision hiện hành. |
| `marketing_releases` | id, tenant_id, page_id, revision_id, approval_id, artifact_id, published_slug, created_by. Trỏ đúng artifact và approval đã review; không sửa artifact trong lúc publish. |
| `marketing_assets` | id, tenant_id, storage_key, checksum, media_type, dimensions, alt_default, status. Chỉ dùng file đã xử lý/đánh dấu ready. |
| `marketing_generation_jobs` | id, tenant_id, page_id, base_revision_id, requested_by, input_snapshot JSONB, input_hash, idempotency_key, status, attempts, lease_until, lease_token, result JSONB, usage, sanitized_error. Snapshot chỉ gồm prompt/facts được phép dùng và version cần cho worker; có thời hạn lưu. Unique tenant + user + idempotency_key. |

`working_revision_id`, `published_release_id`, `approval_id`, `artifact_id` phải tham chiếu đúng page, revision và tenant, không chỉ đúng UUID. Con trỏ vòng được tạo FK theo thứ tự migration phù hợp. Review metadata không được sửa nội dung revision; publication và audit dùng cùng transaction. Dùng JSONB cho document đã validate, giữ khóa và quan hệ phân quyền ở cột riêng.

Áp dụng ENABLE/FORCE RLS cho bảng tenant; kiểm thử bằng role runtime không phải superuser/BYPASSRLS. Public chỉ được đọc projection của release hiện hành qua đường truy cập chuyên biệt, không cấp quyền SELECT bảng revision/draft cho anonymous. Worker thiết lập context đúng tenant cho từng job và xóa context khi kết thúc transaction. [PostgreSQL: Row Security Policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html).

## 9. State, review và publication

Trạng thái hiển thị có hai trục:

- **Bản làm việc:** Nháp → Chờ duyệt → Cần chỉnh sửa hoặc Đã duyệt.
- **Trang công khai:** Chưa xuất bản / Đang công khai release N / Đã gỡ.

Trang có thể đồng thời “Đang công khai v5” và “Bản nháp v7”. Job AI có state riêng: queued/running/succeeded/failed/cancelled/unknown; không dùng state job để quyết định public.

Quy trình publish:

1. Client lưu xong nội dung, nhận revision và `lockVersion` hiện tại.
2. Backend tạo và lưu preview artifact + manifest đã validate cho revision này trong `marketing_render_artifacts`; review hiển thị chính artifact đó. Render lại do nâng version renderer tạo artifact mới và phải duyệt lại.
3. Chủ khách sạn tick checklist, gửi approval cho revision + manifest hash. Kiểm tra tự động phải không còn lỗi chặn; warning cần xác nhận cụ thể.
4. Publish gửi `revisionId`, `approvalId`, `manifestHash`, `expectedLockVersion`, `expectedPublishedReleaseId` và Idempotency-Key.
5. Trong transaction ngắn: xác thực membership/quyền/thuê bao, khóa tenant theo convention rồi khóa page; xác nhận revision vẫn là bản làm việc, approval/hash còn đúng, slug không trùng, artifact/ảnh sẵn sàng và bản live chưa bị tab khác thay.
6. Tạo release hoặc dùng artifact đã duyệt, cập nhật con trỏ + published_slug nguyên tử, audit và commit. Lỗi bất kỳ giữ nguyên trang live.
7. Public luôn giải quyết release hiện hành từ DB; ở MVP dùng `Cache-Control: no-cache` và ETag có release ID, không bật cache toàn trang ở CDN. Trang bị gỡ/tạm ngưng trả 404, không phục vụ cache cũ.

Lưu revision mới làm approval cũ không còn dùng để publish bản mới. `409 revision_conflict` yêu cầu tải thay đổi/so sánh; không âm thầm ghi đè. Nhấn publish lặp với cùng idempotency key trả cùng kết quả; cùng key nhưng payload khác trả 409.

Khôi phục chỉ chọn release đã được duyệt trước đó, kiểm tra quyền/asset/slug còn hợp lệ rồi đổi con trỏ nguyên tử và audit. Không dựng lại bằng renderer mới để giả là cùng release. Gỡ trang đặt con trỏ live về null; draft và lịch sử còn nguyên. Sau gỡ, public GET phải trả 404 kể cả request có ETag cũ.

## 10. API contract đề xuất

Prefix quản lý: `/api/tenants/{tenant_id}/marketing`. Tất cả mutation cần session + CSRF + kiểm tra tenant ở server. Các path dưới đây là contract mới.

| Method/path | Hành vi |
| --- | --- |
| `GET /templates` | Mẫu/version/biến cần nhập; không chứa secret hoặc system prompt nội bộ. |
| `GET, PUT /brand` | Đọc/cập nhật hồ sơ có optimistic version; trang live chỉ thay khi tạo revision mới và publish. |
| `GET, POST /pages` | Danh sách phân trang / tạo page nháp. |
| `GET, PATCH /pages/{id}` | Đọc page và revision heads / sửa tên quản trị với expected version. |
| `POST /pages/{id}/revisions` | Lưu document, `baseRevisionId`, `expectedLockVersion`; trả revision mới, không đổi release live. |
| `POST /pages/{id}/generations` | Nhận prompt/template/target section/base revision; kiểm tra quota, ghi durable job; trả 202 + job ID. |
| `GET /generation-jobs/{jobId}` | Tiến độ, lỗi có thể xử lý, đề xuất JSON khi xong. Kết quả chưa áp dụng là dữ liệu riêng tư. |
| `POST /generation-jobs/{jobId}/apply` | Áp dụng proposal thành revision mới với expected base/version; stale trả 409. |
| `POST /pages/{id}/review-requests` | Tạo preview manifest cho revision + kết quả kiểm tra; gửi vào luồng review. |
| `GET /pages/{id}/previews/{manifestHash}` | HTML của đúng manifest, cần đăng nhập/quyền; no-store + noindex; nhúng iframe sandbox không cho script/form. |
| `POST /pages/{id}/reviews` | approve hoặc request_changes; ghi revision/hash/checklist/note. |
| `POST /pages/{id}/publish` | Contract atomic như mục 9; trả release ID, revision và public URL. |
| `POST /pages/{id}/unpublish` | Gỡ trang, có expected live release/version và idempotency. |
| `GET /pages/{id}/releases` | Lịch sử các bản đã xuất bản trong tenant. |
| `POST /pages/{id}/restore` | Chọn targetReleaseId + expected live/version; khôi phục bản đã duyệt. |
| `POST /assets` | Upload giới hạn loại/kích thước, xác thực ảnh thật, xử lý lại raster, loại EXIF; MVP không nhận SVG và URL để server tải tùy ý. |
| `GET /p/{siteSlug}/{pageSlug}` | HTML public; chỉ published release của tenant còn active. Không nhận query `draft=true` để mở nháp. |

422 cho lỗi cấu trúc/thiếu facts; 403 thiếu quyền; 409 xung đột revision/slug/idempotency; 429 quota. Job AI lỗi không xóa revision; UI giữ prompt để sửa/thử lại. URL preview cần xác thực; noindex là bổ sung, không phải biện pháp kiểm soát truy cập.

## 11. AI worker, quyền và bất biến PMS

**Worker:** thêm durable queue bằng PostgreSQL + CLI worker riêng, phù hợp stack hiện tại; không khởi tạo thread tạm trong request Flask. Claim job bằng lease trong transaction ngắn; gọi AI ngoài transaction/khóa tenant. Sau khi có kết quả, xác minh schema và cập nhật trạng thái bằng lease token để worker cũ không ghi đè worker mới. Khi Apply, kiểm tra lại quyền và phiên bản.

Adapter AI độc lập nhà cung cấp, khóa chỉ ở backend. Lưu template/model version, usage và mã lỗi đã làm sạch. Giới hạn đồng thời, tổng token và ngân sách theo tenant; reserve quota trước khi gọi và reconcile khi hoàn tất. Chỉ retry lỗi tạm thời có thể xác định an toàn, giới hạn số lần và backoff. Timeout sau khi provider có thể đã nhận request chuyển unknown; đối chiếu trạng thái/idempotency của provider nếu có, không tự gửi lại vô hạn gây tính phí lặp. Job lease hết hạn nhưng đang gọi provider cũng theo quy tắc unknown này.

**Quyền MVP:** thêm action `marketing.view`, `marketing.write`, `marketing.generate`, `marketing.review`, `marketing.publish`, `marketing.unpublish` và feature `AI_MARKETING_PAGES`. HOTEL_OWNER được thao tác; các role còn lại chưa được cấp mặc định. UI và server đồng nhất; không sửa constraint role để thêm MARKETING_EDITOR ở MVP. Nếu cần phân công/tách người duyệt, thêm permission grant riêng ở giai đoạn sau và không dựa vào việc ẩn nút.

**Thuê bao:** thiết kế đề xuất giữ trang live khi gói hết hạn nhưng chặn tạo/chỉnh/AI/publish mới theo entitlement. Cho chủ khách sạn gỡ trang khi gói hết hạn bằng ngoại lệ hẹp cho action unpublish, vẫn cần xác thực, membership và CSRF; kiểm chứng với cơ chế entitlement đang được tích hợp. Tenant suspended không public trang, bất kể release còn lưu. Đây là policy đề xuất cần chốt với chính sách SaaS trước rollout.

**Bất biến nghiệp vụ:** module không tạo/sửa reservation, không điều chỉnh occupancy, inventory, giá/ARI, không gửi Channex. CTA chỉ chuyển người dùng tới kênh đặt phòng; mọi kiểm tra chỗ trống/giá và chống overbooking thuộc booking engine. Không dùng giá cơ bản trong RoomType để khẳng định giá có thể đặt hoặc phòng còn trống. Worker không dùng global SYSTEM bypass để đọc dữ liệu khách sạn khác.

**Thời gian:** lưu UTC, hiển thị theo `Tenant.settings.timezone` (mặc định trong model: `Asia/Ho_Chi_Minh`). MVP chưa hẹn giờ publish; ưu đãi có hạn chỉ được dùng sau khi có cơ chế xử lý hết hạn hoặc quy trình xác nhận và gỡ rõ ràng. Không xem ngày giờ máy người duyệt là chuẩn lưu DB.

**Public data:** tạo projection tối thiểu cho published site/page/release và trạng thái tenant. Public resolver tra slug bằng repository chuyên biệt/role chỉ có quyền đọc projection; không bật `is_service` hay SYSTEM toàn cục cho anonymous. Cache key phải chứa site/page/release, không chỉ pageSlug. Draft ảnh chưa công khai cần endpoint có quyền hoặc signed URL ngắn hạn; ảnh đã live là bản sao public bất biến, không đưa draft khác vào cùng prefix public. Không xóa ảnh/asset version đang được release hay revision cần giữ tham chiếu.

## 12. Các increment triển khai và kiểm chứng

Các đường dẫn trong cột module mới là đề xuất cần tạo. Chỉ chạy migration sau khi phục hồi baseline của checkout và xem lại migration heads hiện hành.

| Increment | Hành vi và module | Kiểm chứng tập trung | Tương thích / rollback |
| --- | --- | --- | --- |
| 0. Baseline & contract | Đối chiếu module còn thiếu với app factory/model registry; hoàn tất PageDocument, action/feature map, policy review và public routing. Không đổi luồng PMS. | Import app sau ghép đủ dependency; route/auth smoke; xác định migration head thật. | Chưa mở feature; giữ nguyên marketing Loha. |
| 1. DB & draft API | Mới `backend/pms_api/marketing/{models,urls,routes,application,schemas}.py`; bổ sung model registry/blueprint; migration mới trong `backend/migrations/versions/` sau khi khôi phục baseline. | Round trip JSON; role/CSRF; composite FK; RLS hai tenant; duplicate slug; lưu xung đột trả 409. | Schema additive; feature tắt mặc định; rollback ứng dụng giữ dữ liệu, chưa drop bảng. |
| 2. Renderer & editor | Mới `backend/pms_api/marketing/rendering.py`, `templates/marketing/`, `static/marketing/`; mới `frontend/src/apps/pms/marketing/{pages,components,hooks}/`; thêm route/menu/policy/draft guard/i18n. | XSS qua text/URL; cùng artifact preview/public; section reorder bằng bàn phím; mobile 320/390px; dirty guard; chuyển tenant hủy request cũ, không hiện draft tenant trước. | Chưa có publish public; giữ renderer/schema version để đọc revision cũ. |
| 3. AI generation | Mới `backend/pms_api/marketing/{ai_provider,generation,jobs}.py`, `prompt_templates/`; command trong `commands.py`, cấu hình trong `config.py` và `.env.example`; mới hook frontend theo dõi job. | Provider giả lập: JSON lỗi, prompt injection, timeout unknown, retry, quota đồng thời, job crash/lease; Apply kết quả cũ trả 409; tenant/job ID chéo bị chặn. | Tắt generate qua flag, editor thủ công còn hoạt động; dừng claim job khi rollback. Không giữ khóa DB lúc gọi AI. |
| 4. Review & publish | Mới `backend/pms_api/marketing/{publication,public_urls}.py`; review page frontend; cấu hình reverse proxy chuyển `/p/*` tới Flask renderer, `/api/*` giữ convention. | Không publish thiếu approval; sửa sau duyệt; publish hai tab; double click; rollback atomic; gỡ + ETag cũ; anonymous không đọc nháp; tenant suspended 404. | Rollback bằng release đã duyệt; giữ asset/render version; quản lý flag và public serving flag riêng để tắt editor không làm mất trang live. |
| 5. Rollout | Mở cho tenant thử nghiệm, theo dõi job failures/latency/usage, publish lỗi, tenant-denied. Không log prompt/facts thô trong access log. | Một luồng thật từ template và một luồng prompt riêng; xem desktop/mobile, duyệt, publish, sửa bản mới không đổi live, restore và gỡ. | Dừng generation/publication khi phát hiện lỗi; vẫn giữ khả năng đọc release hiện hành và gỡ trang có quyền. |

Các file test mới theo convention: `backend/tests/test_marketing_drafts.py`, `test_marketing_generation.py`, `test_marketing_publication.py`, `test_marketing_tenant_isolation.py`; frontend test đặt cạnh module/hook mới và mở rộng `frontend/src/app/App.test.js` cùng kiểm tra quyền hiện có. PostgreSQL test dùng database test riêng, không dùng production. Browser test chỉ thêm hạ tầng nếu dự án chưa có, không mặc định đã có Playwright.

## 13. Acceptance criteria

- [ ] Chọn mẫu hoặc nhập prompt riêng đều tạo được proposal; sửa prompt trước khi gọi AI.
- [ ] AI lỗi hoặc timeout giữ nguyên nội dung đã lưu và bản đang live.
- [ ] Chỉnh thủ công, ẩn/đổi thứ tự section, lưu/đọc lại không mất dữ liệu.
- [ ] Thay đổi chưa lưu được cảnh báo; hai tab không ghi đè âm thầm.
- [ ] Preview desktop/mobile dùng đúng artifact, không có quyền public draft.
- [ ] Có checklist và ghi nhận người duyệt/revision/manifest hash.
- [ ] Publish bị server chặn nếu thiếu duyệt, sai quyền, sai tenant hoặc revision đã thay đổi.
- [ ] Publish thành công hiển thị đúng artifact được duyệt; thao tác lặp không tạo release lặp.
- [ ] Bản nháp mới không làm đổi trang live; restore và gỡ có audit.
- [ ] Anonymous chỉ đọc public projection, không đọc prompt, draft, job hay ảnh riêng.
- [ ] Tenant A không đọc/sửa/preview/publish/restore asset hoặc nội dung tenant B; role hệ thống không mặc nhiên được truy cập.
- [ ] HTML public có title/meta/canonical và nội dung đọc được; liên kết CTA và ảnh hợp lệ; không có placeholder chặn.
- [ ] Màn hình dùng được tại 320px, 390px và desktop; thao tác bàn phím có focus và nhãn rõ.
- [ ] Không phát sinh thay đổi reservation/inventory/rate/ARI hoặc lời gọi Channex từ workflow builder.

## 14. Các quyết định còn mở khi chuẩn bị triển khai

1. Provider AI, ngân sách/hạn mức tenant, quy định lưu prompt và thời hạn lưu job thất bại.
2. Object storage, giới hạn upload và thời hạn giữ revision/asset; không xóa asset đang được release giữ tham chiếu.
3. Chính sách thuê bao cho trang đã live và ngoại lệ gỡ trang khi hết hạn như đề xuất ở mục 11.
4. Có cần nhân viên biên tập và người duyệt độc lập hay vẫn chỉ HOTEL_OWNER; đây là mở rộng quyền, không phải điều kiện để review MVP.
5. Tên miền public thực tế và rewrite `/p/*` trên hạ tầng đang dùng. Không tự cấu hình DNS/deploy trong bước thiết kế này.

## 15. Phạm vi kiểm chứng bản thiết kế

Đã đối chiếu các điểm tích hợp trong bảng hiện trạng với file thực tế và tham khảo tài liệu chính thức được liên kết ở trên. Mockup đi kèm mô phỏng thao tác cục bộ, không gọi AI, không lưu nghiệp vụ và không xuất bản trang thật. Kiểm tra tĩnh đã đạt: cú pháp JavaScript, 40 HTML ID không trùng, đích label và truy vấn ID tĩnh tồn tại, JSON ví dụ hợp lệ, không có lời gọi mạng trong mockup và không có khoảng trắng cuối dòng. Chưa kiểm tra hiển thị bằng trình duyệt hoặc chạy app/build/test tích hợp; checkout còn thiếu các phụ thuộc đã nêu.

Lưu ý lưu trữ: tài liệu Markdown này nằm trong workspace; `.gitignore` hiện bỏ qua `*.md`, nên muốn đưa tài liệu vào commit sau này cần xử lý quy tắc ignore hoặc thêm file có chủ đích. Bước thiết kế chưa thay đổi Git index.
