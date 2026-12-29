# Design pattern trong backend PMS

Tài liệu đối chiếu trực tiếp với `backend/pms_api` của `pms_project`. Các sơ đồ thể hiện thành phần được sử dụng trong luồng chạy, tên hàm/lớp thực tế và nơi chịu trách nhiệm giao dịch. Mã Mermaid, SVG và PNG nằm trong [patterns](patterns/).

## Tổng quan

![Các design pattern phối hợp trong backend PMS](patterns/00-overview.png)

| Pattern | Vai trò trong PMS | Nguồn triển khai |
| --- | --- | --- |
| Application Factory | Tạo ứng dụng Flask và bộ dịch vụ riêng cho từng ứng dụng. | `backend/pms_api/__init__.py`: `create_app`; `composition.py`: `compose_services`. |
| Simple Factory có registry | Tập trung việc tạo adapter OTA theo nhà cung cấp. | `composition.py`: `channel_adapter`; `channels/factory.py`: `ChannelAdapterFactory`. |
| Adapter | Chuyển thao tác PMS thành HTTP/JSON của Channex; chuẩn hóa kết quả và lỗi. | `channels/ports.py`: `ChannelAdapter`; `channels/client.py`: `ChannexClient`. |
| Repository | Đóng gói một phần truy vấn nghiệp vụ, điều kiện tenant và khóa dữ liệu. | `bookings/ports.py`, `bookings/repository.py`, `pricing/ports.py`, `pricing/repository.py`. |
| Strategy | Hoán đổi thuật toán tính mức giảm giá khuyến mãi. | `pricing/strategies.py`; `pricing/engine.py`: `promotional_discount`, `apply_pricing`. |
| Observer | Phát audit đồng bộ đến bộ ghi thông báo và bộ lập lịch đồng bộ OTA. | `events.py`: `EventBus`; `composition.py`; `security.py`: `audit`. |

Application Factory là mẫu khởi tạo ứng dụng của Flask. `ChannelAdapterFactory` là Simple Factory dùng bảng đăng ký builder, chưa phải cấu trúc Factory Method dựa trên lớp con ghi đè phương thức tạo. `Protocol` mô tả hợp đồng theo structural typing; không phải đối tượng trung gian được tạo thêm mỗi lần gọi.

## 1. Application Factory: tạo ứng dụng và lắp ghép các phụ thuộc

![Application Factory](patterns/01-application-factory.png)

**Cách hoạt động.** Điểm vào gọi `create_app(environ, env_file=...)`. Hàm tạo đối tượng Flask, nạp cấu hình, đăng ký model, rồi gọi `compose_services()` để tạo `EventBus`, factory OTA và ba repository. Các dịch vụ được lưu trong `app.extensions["pms_services"]`. Tiếp đó ứng dụng khởi tạo SQLAlchemy/Migrate, cơ chế bảo mật, Blueprint và lệnh CLI trước khi trả đối tượng `app`.

**Lý do áp dụng.** Hai lần gọi `create_app` có bus và factory riêng. `FlaskRuntime` tra cứu dịch vụ qua `current_app`, vì vậy request đang chạy lấy đúng ứng dụng và đúng ngữ cảnh. `db.session` là session theo ngữ cảnh, không phải một session giao dịch được chia sẻ giữa tất cả request.

**Phạm vi.** Không gọi thiết kế này là Singleton: nguồn cho phép tạo nhiều ứng dụng và kiểm thử xác nhận các dịch vụ không bị dùng chung giữa chúng. `compose_services` chỉ lắp ghép các phụ thuộc; không truy vấn database hay gọi nhà cung cấp.

Nguồn: `backend/pms_api/__init__.py`, `composition.py`, `adapters/flask_runtime.py`, `ports.py`.

## 2. Simple Factory: tạo OTA adapter tại một nơi

![Simple Factory cho OTA](patterns/02-channel-factory.png)

**Cách hoạt động.** Các entry point quản trị, nghiệp vụ khách sạn, liên kết gói giá, xem trước ARI và worker gọi `channel_adapter(environment, api_key)`. Hàm này lấy `runtime().channels` rồi gọi `create(provider, environment, api_key)`. Factory tìm builder trong `_builders`; provider mặc định `channex` tạo `ChannexClient`. Provider không được đăng ký gây `ProviderError("channel_provider_unsupported")` trước khi tạo client.

**Lý do áp dụng.** Worker và lớp ứng dụng không cần tự chọn constructor cụ thể. Có thể đăng ký builder mới bằng `register(provider, builder)` cho từng ứng dụng. Factory từ chối đăng ký trùng tên để tránh thay đổi provider ngoài ý muốn.

**Phạm vi.** Hiện nguồn chỉ đăng ký Channex mặc định. Registry và kiểm thử với provider giả chứng minh khả năng thay thế ở điểm khởi tạo; các màn hình quản trị Channex vẫn có nghiệp vụ riêng của Channex. Việc thêm một OTA thật cần adapter tương ứng, hợp đồng đủ thao tác và kiểm thử tích hợp riêng.

Nguồn: `backend/pms_api/channels/factory.py`, `composition.py`, `channels/service.py`, `channels/application.py`, `channels/remote_application.py`, `admin/channex_remote_application.py`.

## 3. Adapter: nối giao diện PMS với Channex

![Adapter Channex](patterns/03-channel-adapter.png)

**Các vai trò.** Application/worker là bên sử dụng; `ChannelAdapter` là hợp đồng cho các thao tác booking/ARI cốt lõi; `ChannexClient` là adapter cụ thể; API Channex là hệ thống bên ngoài cần tích hợp. `ChannexClient` đáp ứng hợp đồng bằng cấu trúc phương thức, không bắt buộc kế thừa `Protocol` trực tiếp.

**Cách hoạt động.** Worker gọi các phương thức như `revision`, `feed`, `ack`, `push_availability`, `push_restrictions`. Adapter kiểm tra mã định danh, tạo đường dẫn, header và JSON, rồi gửi qua transport HTTP trong `_request`. Phản hồi được giới hạn kích thước, kiểm tra cấu trúc và danh tính khi phù hợp trước khi đưa về PMS. Lỗi HTTP, lỗi kết nối hoặc phản hồi không hợp lệ được quy về `ProviderError`; các lỗi tạm thời phù hợp được đánh dấu để cơ chế worker quyết định retry.

**Lý do áp dụng.** Quy tắc HTTP và định dạng của nhà cung cấp được gom trong adapter. Kiểm thử có thể truyền transport giả mà không gọi Internet. Adapter không tự quyết định commit dữ liệu đặt phòng hay lịch ACK.

Nguồn: `backend/pms_api/channels/ports.py`, `channels/client.py`, `channels/errors.py`, `channels/service.py`.

## 4. Repository và Ports: tách một phần truy cập dữ liệu

![Repository và dependency injection](patterns/04-repository.png)

**Cách hoạt động.** Các hàm như `find_reservation`, `totals`, `load_booking_data` trong application đặt phòng gọi `runtime().reservations`. Trong ứng dụng Flask, thuộc tính này trỏ đến `SQLAlchemyReservationRepository` đã được lắp ghép. Repository dùng session do bên gọi cung cấp để truy vấn model. Các truy vấn đặt phòng giữ điều kiện `tenant_id`; khi cần khóa, `find_reservation(..., locked=True)` sử dụng `SELECT ... FOR UPDATE`.

Pricing cũng dùng `runtime().pricing` theo `PricingRepository` để lấy khách sạn, tỷ giá, quy tắc, khuyến mãi và voucher. `SQLAlchemyRevisionRepository` cung cấp kiểm tra receipt và lập lịch ACK qua hàng đợi. `use_runtime(...)` cho phép kiểm thử thay repository bằng đối tượng Python và khôi phục ngữ cảnh cũ khi kết thúc.

**Lý do áp dụng.** Application phụ thuộc vào thao tác dữ liệu có ý nghĩa nghiệp vụ thay vì phải lặp toàn bộ câu truy vấn. Việc chọn tenant, thứ tự ưu tiên và cơ chế khóa có điểm tập trung để kiểm tra.

**Phạm vi.** Repository đã áp dụng ở những luồng nêu trên; backend chưa tách toàn bộ SQLAlchemy khỏi lớp application. Các thao tác tạo/sửa và nhiều mô-đun vẫn dùng `db.session` trực tiếp. Repository không tự commit; chủ giao dịch là HTTP hook hoặc worker/CLI. Không mô tả toàn bộ backend là Clean Architecture hoàn chỉnh.

Nguồn: `backend/pms_api/bookings/application.py`, `bookings/ports.py`, `bookings/repository.py`, `pricing/ports.py`, `pricing/repository.py`, `channels/repository.py`, `ports.py`.

## 5. Strategy: hoán đổi thuật toán khuyến mãi

![Strategy tính khuyến mãi](patterns/05-pricing-strategy.png)

**Các vai trò.** `PromotionStrategy.discount(policy, nightly)` là hợp đồng thuật toán. `PercentagePromotion` tính giảm theo phần trăm và làm tròn bốn chữ số thập phân. `StayPayPromotion` gom đêm theo từng phòng rồi miễn các đêm rẻ nhất theo số chu kỳ `stayN`/`payM`. `promotion_strategy(kind)` chọn implementation; `promotional_discount` là điểm dùng chung của pricing engine.

**Cách hoạt động.** `apply_pricing` áp dụng giá theo ngày và tối đa một quy tắc giá cho mỗi đêm, sau đó lọc khuyến mãi đủ điều kiện. Với mỗi ứng viên, engine gọi Strategy để lấy số tiền giảm. Engine chọn ứng viên giảm nhiều nhất; ID tăng dần phân xử khi bằng nhau. Mức giảm được giới hạn bởi tổng tiền, phân bổ lại vào các đêm và lưu trong `pricingSnapshot`.

**Ví dụ.** Ba đêm cùng phòng giá 100, 20, 80 có tổng 200. Khuyến mãi 12,5% giảm 25; “ở 3 trả 2” giảm 20 là đêm rẻ nhất. Engine chọn giảm 25, tổng còn 175. Nếu phần trăm là 5%, engine chọn “ở 3 trả 2” và tổng còn 180. Đêm thuộc hai phòng khác nhau không được gộp để đủ chu kỳ miễn đêm.

**Phạm vi.** Strategy này áp dụng cho mức giảm của promotion. Kiểm tra điều kiện, lựa chọn ứng viên và phân bổ giá vẫn do engine/domain đảm nhiệm. Voucher được xử lý riêng; khi có voucher hợp lệ, engine không cộng dồn thêm promotion. Không gọi toàn bộ quy tắc weekend/seasonal hay voucher là các Strategy đã triển khai.

Nguồn: `backend/pms_api/pricing/strategies.py`, `pricing/engine.py`, `pricing/domain.py`.

## 6. Observer: audit, thông báo và lập lịch OTA trong cùng giao dịch

![Observer và ranh giới giao dịch](patterns/06-audit-observer.png)

**Cách đăng ký.** `compose_services` tạo bus riêng cho ứng dụng rồi đăng ký `notify_audit` trước `enqueue_channel_audit`. Hai hàm này gọi lần lượt `notifications_application.emit_audit` và `channels.service.enqueue_audit`. Subscriber OTA chỉ chạy với audit có `tenant_id`; từng handler tiếp tục tự lọc sự kiện và điều kiện nghiệp vụ phù hợp.

**Cách phát sự kiện.** Application gọi `security.audit`, hàm tạo `AuditLog`, thêm vào session rồi `publish(entry)`. `EventBus` gọi từng subscriber theo thứ tự trên cùng luồng thực thi. Handler thông báo ghi `Notification`; handler OTA ghi/coalesce `ChannelJob` hoặc giữ khoảng ARI đang chờ. Bus tránh đăng ký trùng cùng subscriber và duyệt một bản chụp danh sách subscriber khi phát.

**Giao dịch.** Bus và subscriber không tự commit. Với yêu cầu HTTP ghi dữ liệu, hook `finish_transaction` commit khi phản hồi thành công, hoặc rollback khi lỗi, trừ nhánh nghiệp vụ có chủ đích dùng `commit_on_error`. Ngoại lệ không được bus nuốt: lỗi subscriber được chuyển về chủ giao dịch. Vì vậy thông báo hoặc lịch OTA không bị xác nhận riêng khi thao tác đặt phòng tương ứng phải rollback. Một kiểm thử PostgreSQL gây lỗi ở subscriber OTA sau khi subscriber thông báo đã chạy xác nhận cả booking, audit và notification đều bị rollback.

**Sau commit.** Tiến trình worker đọc job đã lưu để thực hiện lời gọi mạng đến Channex. Với booking revision, receipt và job ACK được lưu trước; job ACK kiểm tra receipt có outcome được chấp nhận trước khi gửi ACK từ xa. Luồng này dùng bản ghi bền vững và retry để phục hồi; không có giao dịch phân tán nguyên tử giữa PostgreSQL và Channex, cũng không bảo đảm gửi mạng đúng một lần.

**Phạm vi.** Observer là bus đồng bộ trong tiến trình, không phải broker bất đồng bộ hoặc hệ thống streaming. `ChannelJob`/receipt hỗ trợ cách xử lý giống transactional outbox cho OTA. `BookingRevisionWorkflow` có mặt trong nguồn và được unit test nhưng worker hiện chạy nhánh điều phối trong `channels/service.py`; không dùng lớp helper đó làm bằng chứng worker đang chạy một Saga framework.

Nguồn: `backend/pms_api/events.py`, `composition.py`, `security.py`, `notifications_application.py`, `channels/service.py`, `channels/publication.py`.

## Những điểm đã chỉnh trong mã nguồn

| Trước khi đối chiếu | Sau khi chỉnh |
| --- | --- |
| Có lớp Strategy nhưng engine lặp lại công thức trong `promotional_discount`. | Engine gọi `promotion_strategy(kind).discount(...)`; giữ thuật toán và quy tắc làm tròn hiện có. |
| Có `EventBus` nhưng `audit` gọi trực tiếp hai handler; bus chưa có subscriber. | Composition đăng ký hai observer; `audit` phát đúng bus của ứng dụng đang chạy. |
| Có factory nhưng application và worker vẫn gọi constructor `ChannexClient` trực tiếp. | Các điểm sử dụng gọi `channel_adapter`; chỉ `channels/factory.py` tạo concrete client. Các mock ở bộ kiểm thử chuyển theo điểm khởi tạo mới. |

Adapter, các repository và Application Factory được giữ theo cấu trúc đang có. Không thêm lớp hoặc mẫu thiết kế chỉ để tăng số pattern trong báo cáo.

## Kiểm chứng và tái tạo sơ đồ

Các kiểm thử bổ sung nằm trong `backend/tests/test_design_patterns.py`, `test_architecture.py` và `test_notifications.py`. Chúng kiểm tra pricing engine thực sự chạy hai Strategy, entry point lấy adapter qua factory, subscriber đúng thứ tự và đúng ứng dụng, lỗi subscriber truyền về chủ giao dịch, và rollback thực tế trên PostgreSQL. Bộ kiểm tra kiến trúc từ chối việc khởi tạo concrete OTA client ngoài factory.

Từ thư mục `backend`, chạy các kiểm thử không cần database liên quan:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_design_patterns tests.test_architecture tests.test_audit_ip tests.test_pricing_values tests.test_m03_channel_rates tests.test_m03_admin_insights tests.test_date_range_queries tests.test_channels_client -q
.\.venv\Scripts\python.exe -m ruff check --no-cache pms_api tests
```

Các kiểm thử `DomainTestCase` cần hai URL dành riêng cho database `pms_test_*`, theo `backend/tests/domain_fixture.py`; không dùng database nghiệp vụ. Kết quả đợt kiểm tra và phạm vi kiểm thử được ghi riêng trong `outputs/design-patterns/verification.json`.

Chạy `design/patterns/build_diagrams.py` bằng Python có Pillow và ReportLab để sinh lại Mermaid, SVG, PNG và PDF bảy trang. Sơ đồ được vẽ từ dữ liệu khai báo trong script; không tự suy diễn từ AST. Khi đổi tên hoặc luồng xử lý trong source, cần cập nhật dữ liệu sơ đồ và đối chiếu lại.
