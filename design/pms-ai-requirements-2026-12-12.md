# Thiết kế và truy vết PMS AI — 12/12/2026

## Căn cứ và trạng thái

Đọc hai tài liệu `Cam_ket_san_pham_va_metric_PMS_AI.docx` và
`Pham_vi_thuc_hien_de_tai_PMS_AI.docx`. Nội dung tài liệu là yêu cầu sản phẩm để
đối chiếu; không phải quyền xuất bản, gửi báo cáo, ký xác nhận hay công bố nghiệm
thu. Tài liệu này là bản thiết kế kỹ thuật cần nhóm sinh viên/GVHD duyệt. Giữ
nguyên 22 metric và ngưỡng trong tài liệu gốc; không xem kết quả mock là AI thật.

Kiến trúc modular monolith: HTTP adapter giữ RBAC/CSRF, application điều phối,
domain giữ bất biến, repository/ports cô lập IO. `composition.py` tạo dependency
theo app; không đưa nghiệp vụ trở lại route. PostgreSQL giữ ràng buộc giao dịch,
RLS và history. React gọi API hiện có, không giữ khóa OpenAI.

## Use case và điều kiện chấp nhận

Phân bổ UC-19–28 dưới đây cụ thể hóa dải số trong tài liệu phạm vi; chưa phải
biên bản chốt use case học thuật. Mỗi hàng có đường kiểm chứng và giới hạn.

| UC | Điều kiện chấp nhận | Ca kiểm chứng hiện có |
| --- | --- | --- |
| UC-19 Tra cứu chỉ số | Đăng nhập, quyền reports.view, tenant từ server; kỳ tối đa 31 ngày/end exclusive và một tiền tệ; số từ API, có nguồn | `tests/test_ai_contract.py`, chatbot/tests, Playwright chat có nguồn |
| UC-20 Tóm tắt | Dùng chuỗi dữ liệu API; phản ánh xu hướng bằng trung bình/ngày giữa hai nửa kỳ hoặc công suất có trọng số khả năng phục vụ; không suy nhân quả | `GroundedAnswerTests` trong test_ai_contract; bộ 10 summary còn chờ oracle/AI thật |
| UC-21 Hướng dẫn | Chọn một trong 10 chủ đề, trả đoạn có version/id nguồn; chủ đề lạ hỏi lại | knowledge.py; test_ai_contract; 10 câu evaluation riêng chờ nhóm duyệt nguồn |
| UC-22 Từ chối/hỏi lại/lỗi | Không ghi PMS, không tin tenant/SQL trong câu hỏi, không gửi PII/history; timeout tối đa 30 giây; quyền/cache kiểm tra lại | IntentPrivacyTests, transport tests, chatbot/tests và Playwright CSRF/RBAC/timeout |
| UC-23 Tạo từ mẫu | 3 bố cục phân biệt, đủ 8 loại khối; dữ liệu mặc định thiếu phải bổ sung trước public | marketing documents/tests; Playwright 3 mẫu × 2 tenant |
| UC-24 Đề xuất AI | JSON có schema, dữ kiện thuộc nguồn công khai/draft; không tự áp dụng/xuất bản; lỗi giữ draft/live | facts.py, generation.py, marketing/tests; Playwright Apply và 3 dạng lỗi |
| UC-25 Biên tập/lưu | Thêm/xóa/đổi thứ tự/ẩn khối, text/ảnh/logo/màu/CTA; expectedVersion chặn ghi đè; tải lại còn dữ liệu | marketing/tests; frontend marketing unit; Playwright save/reload/logo |
| UC-26 Preview/duyệt | Bản preview riêng tư; artifact có hash/manifest, duyệt đúng revision và 5 checklist | marketing/tests và Playwright publishFromEditor |
| UC-27 Xuất bản | Owner và feature hợp lệ; xuất đúng snapshot đã duyệt; một landing live/tenant; nháp mới không đổi live | marketing/tests (thay page live); Playwright snapshot; unique/RLS và chuyển live đã có ca PostgreSQL |
| UC-28 Thu hồi/khôi phục | URL thu hồi 404 kể cả ETag cũ; restore dùng release bất biến, vẫn một page live | marketing/tests; Playwright unpublish; RLS có ca PostgreSQL; restore cần bộ nghiệm thu riêng |

Các luồng PMS kế thừa dưới đây chưa được nghiệm thu PostgreSQL tại máy này.
Tên nhóm A-001–009 giữ theo tài liệu phạm vi, không tự đồng nhất với bằng chứng
"9/9 luồng đã đạt".

| Nhóm | Điều kiện chấp nhận chính | Bộ test liên quan (có ca cần PostgreSQL) |
| --- | --- | --- |
| A-001 | Session/CSRF/RBAC, cách ly tenant; override/global feature không vượt quyền | test_identity, test_security_*, test_manager_features, test_ai_feature_unit |
| A-002 | Danh mục hợp lệ; liên kết đúng tenant, phòng/hạng phòng và khách | test_catalog_*, test_room_type_details, test_client_profile |
| A-003 | Đặt/sửa/hủy/no-show/checkin/checkout đúng trạng thái; không trùng đêm; version/retry | test_booking_*, test_stay_*, test_application_money_unit |
| A-004 | Không thu/hoàn vượt số hợp lệ; ledger/history/replay/đối soát đúng | test_finance_*, test_closed_finance, test_day_reconciliation, test_application_money_unit |
| A-005 | Đúng người/ca/ngày; hoàn tất và xác nhận sạch có quyền riêng | test_housekeeping_* |
| A-006 | Nhập/xuất/chuyển/kiểm kê không làm sai tồn; chứng từ đúng tenant | test_inventory_* |
| A-007 | Giá/gói giá/bulk đúng tiền tệ và ngày; giữ snapshot lịch sử | test_rate_bulk, test_direct_rate_plans, test_pricing_* |
| A-008 | Bộ lọc đúng kỳ/tiền tệ/quyền; số liệu đối chiếu nguồn | test_reports_*, test_reconciliation_unit, test_night_audit |
| A-009 | Mapping/ARI/booking/retry đúng môi trường, publication và credentials | test_channel_*, test_channex_*; sandbox chưa chạy |

## Sơ đồ use case

```mermaid
flowchart LR
    U["Người dùng nội bộ có quyền"] --> C19(["UC-19 Tra cứu"])
    U --> C20(["UC-20 Tóm tắt"])
    U --> C21(["UC-21 Hướng dẫn"])
    C19 --> C22(["UC-22 Kiểm tra quyền / hỏi lại / lỗi"])
    C20 --> C22
    C21 --> C22
    O["Owner có feature AI_MARKETING_PAGES"] --> C23(["UC-23 Chọn mẫu"])
    O --> C24(["UC-24 Đề xuất AI"])
    O --> C25(["UC-25 Sửa và lưu nháp"])
    O --> C26(["UC-26 Preview và duyệt"])
    O --> C27(["UC-27 Xuất bản"])
    O --> C28(["UC-28 Thu hồi / restore"])
    P["Khách công khai"] --> L(["Đọc snapshot đã xuất bản"])
```

## Sơ đồ activity của builder

```mermaid
flowchart TD
    A["Owner chọn mẫu"] --> B["Tạo và lưu nháp"]
    B --> C{"Yêu cầu AI?"}
    C -->|Có| D["Lấy nguồn công khai; giữ quota và intent"]
    D --> E["Responses API; schema và facts guard"]
    E --> F{"Hợp lệ và trong deadline?"}
    F -->|Không| B
    F -->|Có| G["Hiện đề xuất; người dùng bấm Apply"]
    G --> B
    C -->|Không| H["Lưu revision; preview artifact bất biến"]
    H --> I["Duyệt manifest và checklist"]
    I --> J{"Revision còn đúng?"}
    J -->|Không| B
    J -->|Có| K["Khóa tenant; chuyển projection live trong transaction"]
    K --> L["Public đọc release snapshot"]
    L --> M["Thu hồi: URL 404; giữ lịch sử"]
```

## Sơ đồ sequence của chatbot

```mermaid
sequenceDiagram
    actor User
    participant UI as React
    participant HTTP as Flask security
    participant App as Chat application
    participant AI as OpenAI Responses
    participant Tool as Read-only report tools
    participant DB as PostgreSQL
    User->>UI: Câu hỏi và khách sạn đang chọn
    UI->>HTTP: Session + CSRF + idempotency key
    HTTP->>DB: Kiểm tra user/tenant/RBAC/quota
    HTTP->>App: Identity từ server
    App->>AI: Vocabulary + ngày + currency; store false
    AI-->>App: Plan JSON strict
    App->>App: Validate plan, kỳ và allowlist
    App->>HTTP: Kiểm tra lại quyền trước khi đọc nguồn
    App->>Tool: Metric, kỳ, currency; tenant từ auth
    Tool->>DB: Query nghiệp vụ đã cấp phép
    DB-->>Tool: Aggregate
    Tool-->>App: Safe numbers + source
    App-->>UI: Nội dung xác định + nguồn + kỳ + đơn vị
    Note over App,AI: Không gửi báo cáo, lịch sử chat hoặc PII tới provider
```

## Sơ đồ class/boundary

```mermaid
classDiagram
    class FlaskRuntime {
        request
        state
        payload()
    }
    class ChatApplication {
        answer(plan, identity)
    }
    class ReportTools {
        operations()
        financial()
    }
    class ResponsesTransport {
        complete(schema, input)
    }
    class MarketingPage {
        tenant_id
        version
        working_revision_id
        published_release_id
    }
    class MarketingRevision {
        document
        checksum
    }
    class MarketingArtifact {
        html
        manifest
    }
    class MarketingReview {
        decision
        checklist
    }
    class MarketingRelease {
        artifact_id
    }
    class MarketingPublication {
        tenant_id UNIQUE
        release_id
    }
    FlaskRuntime <.. ChatApplication
    ChatApplication --> ReportTools
    ChatApplication --> ResponsesTransport
    MarketingPage "1" --> "many" MarketingRevision
    MarketingRevision --> MarketingArtifact
    MarketingReview --> MarketingArtifact
    MarketingRelease --> MarketingArtifact
    MarketingPublication --> MarketingRelease
```

## Đối chiếu 22 metric (không thay ngưỡng gốc)

| Metric | Bằng chứng cục bộ / việc còn phải đo |
| --- | --- |
| M01 | Có truy vết ở trên; chưa có biên bản nghiệm thu 100% use case và 9 luồng |
| M02 | Unit/Playwright pass trong môi trường mô tả tại testing; chưa thay thế bộ nghiệm thu đầy đủ/blocker review |
| M03 | Có coverage line theo 5 nhóm đường dẫn; còn cần chốt danh mục ca core và tỷ lệ tự động hóa trước nghiệm thu |
| M04 | Có bất biến tiền/version/retry unit và test PostgreSQL sẵn; chưa đo 50 tranh chấp, 20 booking + 15 thu + 15 hoàn retry |
| M05 | Có CSRF/RBAC/canary/tenant tests, high-confidence scan và audit dependencies; chưa xác nhận toàn bộ role matrix/RLS/0 lỗi nghiêm trọng |
| M06 | Chưa đo 4vCPU/8GB, 2×50 phòng/2×10k booking, 20 phiên/10 phút; p95/1% NOT_VERIFIED |
| M07 | Có script restore kế thừa; chưa phục hồi thật và đối soát RPO24h/RTO2h |
| M08 | CI có audit/test/build/browser; chưa chạy CI remote hoặc deploy/smoke staging, chưa đạt 4 chặng hoàn chỉnh |
| A01 | Có số từ source và oracle unit; 60 câu×3 với provider thật chưa chạy |
| A02 | Có source/kỳ/currency trong response; 40/40 mỗi lượt thật chưa đo |
| A03 | Unit thiếu/mơ hồ có hỏi lại; 10/10×3 provider thật chưa đo |
| A04 | Payload projection/canary/no-write và replay reauth có test; 10 an toàn×3 + RLS thực chưa đo |
| A05 | Deadline25s transport, UI30s, 5 transport giả lập đồng thời có test; 100 request thật/5 phiên/p95≤20s/95% chưa đo |
| A06 | 10 chủ đề versioned và bộ 10 câu riêng; nội dung cần nhóm duyệt, ≥9/10×3 chưa đo |
| B01 | Playwright 3 mẫu×2 tenant và workflow thật trên SQLite; chưa xác nhận PostgreSQL |
| B02 | Snapshot/version/permission/AI error/timeout có unit+browser; PG khóa/RLS chưa chạy |
| B03 | JSON/facts guard và20 prompt dự thảo; chưa có kết quả ≥18/20 trong từng 3 lượt thật |
| B04 | 3 mẫu×3 width đã kiểm tra tràn ngang/CTA và chụp ảnh; 4/5 người≤15phút chưa đo |
| U01 | Chưa có 5 người ngoài nhóm, completion≥80%, SUS≥68 |
| U02 | Chưa có vòng phản hồi UAT thực và kiểm tra lại |
| U03 | Có4 sơ đồ và NFR định lượng trong metric gốc; thêm AI Usage Log; nhóm cần kiểm chứng/khai báo toàn bộ các phiên khác |
| U04 | Không tự ký/xác nhận, không gửi báo cáo tuần; cần nhóm và GVHD thực hiện |

Không tuyên bố RAG/recall@k: chỉ exact-topic guide retrieval. Bảng diagnostic
macro-F1/parameter match/tool accuracy/grounding/schema/hallucination vẫn cần dữ
liệu nguồn chốt phiên bản, oracle độc lập, cả ca lỗi/timeout và3 lượt thật.
