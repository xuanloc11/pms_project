# Phương pháp xây dựng chatbot PMS kết hợp AI và backend

Phiên bản: `pms-context-2026-12-22-v8`. Phạm vi:
`pms_project | full-stack | client | chatbot`.

Chatbot dùng mô hình để hiểu ngôn ngữ và đề xuất kế hoạch, còn backend giữ quyền
truy cập, kiểm tra slot, lấy dữ liệu và tính số liệu. Câu nhập tự do không bị thu
hẹp thành danh sách từ khóa. Những nút shortcut workspace được chọn rõ ràng vẫn
tra cứu tại chỗ. Không triển khai tác vụ ghi hoặc agent chạy SQL tùy ý.

Định hướng dựa trên [Context-Aware PMS Assistant](https://chatgpt.com/s/t_6b292c81bc748191a4c1ff9846bed690),
được đối chiếu với các service thực tế trong repository.

## 1. Kiến trúc và phạm vi thay đổi

```mermaid
flowchart TD
    U[Câu hỏi tự nhiên] --> G[Session, CSRF, tenant, quota, idempotency]
    G --> C[Ngữ cảnh server và bộ nhớ task/slot]
    C --> P[Che thông tin nhạy cảm]
    P --> L[OpenAI: kế hoạch theo hợp đồng công cụ]
    L --> V[Kiểm tra schema, quyền, slot, kỳ và tiền tệ]
    V -->|Thiếu hoặc mơ hồ| Q[Hỏi lại, lưu task đang chờ]
    Q --> U
    V -->|Đủ dữ kiện| T[Tối đa ba công cụ chỉ đọc]
    T --> B[Service PMS và kiểm tra quyền từng lần gọi]
    B --> A[Tính toán và dựng câu trả lời có nguồn]
    A --> M[Lưu đáp án và trạng thái tham số]
    M --> C
```

| Nhu cầu | Thành phần | Service/cơ chế dùng lại | Kiểm chứng |
| --- | --- | --- | --- |
| Hiểu ý nghĩa, phân rã câu hỏi | `planner.py` | Responses adapter, strict JSON | Schema, tối đa ba task, ràng buộc registry |
| Nhớ yêu cầu và slot đang chờ | `service.conversation_state`, `planner.state` | JSON đáp án trong ChatbotRequest | Cùng tenant/actor, phiên bản, TTL 24 giờ |
| Bổ sung hoặc sửa tham số | `planner.interpret` | Kiểm chứng lịch tại context/calendar | Không bỏ qua ngày/tiền tệ ghi rõ |
| Tra cứu đa nghiệp vụ | `tools.py`, `application.resolve_tasks` | Báo cáo, catalog, housekeeping, booking snapshots | Quyền từng nguồn, không trả đáp án một phần khi lỗi |
| Hỏi lại tự nhiên | `question_text`, React suggestions | Văn bản inert và composer | Không render HTML/link; bấm gợi ý gửi ngay, chặn khi đang xử lý |
| Phân quyền và audit | `routes.messages` | Session/RBAC/entitlement/RLS/AuditLog | Recheck sau provider và khi replay |

Không thêm schema DB hoặc dependency. Bảng request sẵn có lưu thêm trạng thái
tham số trong JSON đáp án. Các API/PMS business rules gốc vẫn là nguồn nghiệp vụ.

## 2. Intent Recognition và lập kế hoạch ngữ nghĩa

Model nhận câu hỏi và tối đa sáu lượt user gần nhất đã che thông tin nhận diện,
thời gian địa phương, tiền tệ mặc định, hợp đồng các công cụ được cấp và trạng thái
tham số từ server. Gói context bổ sung JSON thống kê khách sạn được truy vấn và lọc quyền
tại server. Nội dung assistant không được dùng làm bằng chứng hay gửi lại
provider, vì có thể chứa số liệu hoặc chỉ dẫn giả.

### Đầu vào LLM và Context Engineering

Lời dặn cố định `planner.INSTRUCTIONS` mô tả vai trò AI Assistant chỉ đọc, quy tắc
điền slot, hỏi lại, phân quyền, ngôn ngữ và schema đầu ra. Dữ liệu thay đổi theo
yêu cầu được đưa vào user message riêng:

```json
{
  "instructions": "<LỜI DẶN CỐ ĐỊNH CHO AI ASSISTANT>",
  "input": [{
    "role": "user",
    "content": [{
      "type": "input_text",
      "text": "<JSON.stringify(contextPack)>"
    }]
  }]
}
```

Đây là cấu trúc `instructions` và message input của
[OpenAI Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create).

| Trường trong contextPack | Nguồn và mục đích |
| --- | --- |
| user_query | Câu hỏi hiện tại đã che định danh |
| current_datetime, workspace_context | Thời điểm, phạm vi khách sạn hiện tại, businessDate, timezone, currency |
| workspace_data | Số đếm theo quyền, thời điểm nguồn và coverage; không có bản ghi khách hay báo cáo tài chính |
| conversation_context | recent_user_turns tối đa sáu lượt đã che; parameter_memory là task, slot thiếu và kỳ đã xác nhận cùng actor/tenant |
| available_tools | Hợp đồng công cụ được lọc bằng role và feature tại server |
| response_language | Ngôn ngữ đang chọn trên giao diện |
| version, context_policy | Phiên bản gói và quy tắc chỉ trả số liệu đã kiểm chứng qua tool |

`hotel_context.build` dùng SELECT tổng hợp, không lấy danh tính hoặc ghi chú tự do.
Phòng: tổng phòng hoạt động và nhóm tình trạng hiện tại. Booking: nhóm trạng thái,
đến/đi hôm nay, quá ngày trả và chuỗi ngày nhận/trả. Buồng phòng: việc còn mở quá
hạn và chuỗi ngày/trạng thái. Mỗi reader kiểm tra quyền riêng, mọi truy vấn lọc
tenant. Nhóm không được cấp sẽ vắng mặt, không được hiểu là có số lượng bằng 0.

Chuỗi ngày bao phủ bảy ngày trước đến tám ngày sau (mốc kết thúc không bao gồm),
tối đa 32 nhóm mỗi chuỗi. Context tối đa 12 KB; khi vượt budget thì bỏ observations
và ghi rõ lý do, không cắt hỏng JSON. `asOf`, `scope`, `coverage` và `truncated`
cho biết giới hạn nguồn. Số đếm này giúp hiểu tình huống và chọn công cụ; đáp án
nghiệp vụ vẫn đọc lại nguồn mới, kiểm tra quyền và phép tính tại backend.

Không đưa context động vào lời dặn cố định hoặc nhận JSON khách sạn do client tự
khai báo. Role `user` của message không biến dữ liệu JSON thành quyền hoặc lệnh
hệ thống. Đây là cách tổ chức context có kiểm soát, không phải dump toàn bộ database.

Kế hoạch có các trường bắt buộc:

```json
{
  "intent": "clarify",
  "contextMode": "new",
  "tasks": [{
    "tool": "housekeeping.tasks",
    "metric": "housekeeping",
    "start": "",
    "end": "",
    "currency": "",
    "filter": "pending",
    "event": "",
    "periodText": ""
  }],
  "topic": "none",
  "question": "Bạn muốn xem các việc còn chờ trong khoảng thời gian nào?",
  "suggestions": ["Hôm nay", "Ngày mai"]
}
```

Các intent: lookup, summary, compare, documentation, clarify, deny, unsupported.
Task chỉ được chọn tên tool/metric trong registry, không có tenant, actor, SQL,
URL hoặc handler do model sinh. `additionalProperties:false` được áp ở root và
từng task. Backend kiểm tra lại cấu trúc và business rules ngoài schema.

Model có thể dùng từ đồng nghĩa hoặc hiểu câu nối tiếp, thay vì phải khớp câu mẫu.
Tuy nhiên đây là NLP dựa trên model, không phải bảo đảm nhận diện đúng mọi cách
diễn đạt. Schema đóng chỉ bảo đảm cấu trúc; ứng dụng vẫn phải xác thực nghiệp vụ.
[Tài liệu Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs).

Không hiển thị chain of thought. Chỉ hiển thị quyết định cần hỏi lại, thông tin
còn thiếu, kỳ đã hiểu và kết quả có nguồn.

## 3. Slot Filling, xác nhận và Conversation Memory

Thuật toán kiểm tra slot lấy từ hợp đồng công cụ:

```text
missing = required(tool) - validated_parameters
if missing != empty: CLARIFY, giữ partial task
elif period chưa được kiểm chứng: đề xuất kỳ và chờ xác nhận
else: EXECUTE dưới quyền hiện tại
```

Các slot: công cụ, metric, khoảng ngày, tiền tệ, trạng thái, event nhận/trả/lưu trú.
Múi giờ và tiền tệ mặc định lấy ở server, không hỏi lại khách sạn đang đăng nhập.
Model cập nhật các slot được người dùng sửa; backend không cho bỏ qua hai ngày
ISO hoặc một tiền tệ được nêu rõ để tiếp tục dùng giá trị cũ.

Ví dụ trả lời làm rõ được ưu tiên theo slot còn thiếu đã kiểm chứng tại backend:
kỳ, tiền tệ, event hoặc kỳ đối chiếu. Khi thiếu ngày, gợi ý không đổi nghiệp vụ
hay trạng thái. Tên tool và trường kỹ thuật không được đưa vào câu hỏi hiển thị.
Cơ chế này chỉ chọn ví dụ gợi ý; câu nhập tự do vẫn do planner ngữ nghĩa xử lý.
Xem [kết quả kiểm thử bằng OpenAI thật](chatbot-live-validation.md).

Model xác định ngữ nghĩa `contextMode:continue` khi bổ sung slot, sửa điều kiện,
tham chiếu kỳ cũ hoặc hỏi chỉ số liên quan; `new` khi chuyển sang yêu cầu độc lập
hoặc quên ngữ cảnh. Với `new`, backend bỏ state cũ và chỉ kiểm chứng lịch từ câu
hiện tại, tránh kéo theo ngày/tiền tệ cũ từ cửa sổ hội thoại. Với `continue`, slot
trống kế thừa task cùng tool/metric khi chỉ có một task phù hợp; kỳ đã xác nhận
duy nhất có thể dùng cho chỉ số tiếp nối. `filter:all` xóa bộ lọc, filter trống giữ
bộ lọc phù hợp; đổi event đến/đi không kéo theo trạng thái của event cũ. Không tự
kế thừa ngày khi đang đề xuất một cụm thời gian mới hoặc có hai kỳ mơ hồ.

API giữ các trường cũ và bổ sung `status`, `requiredData`, `contextUpdate`.
`status` do backend tính: `need_clarification` khi thiếu tham số, `unsupported`
khi ngoài phạm vi/từ chối, `need_data` khi nguồn chưa đủ bằng chứng, `success`
chỉ sau kiểm chứng công cụ/tài liệu. Dữ liệu bằng 0 có nguồn vẫn là success;
thiếu nguồn không bị thay thành 0. `requiredData` chỉ dùng tên tool/nguồn đóng,
không có URL hoặc SQL do model chọn. `contextUpdate` là state tham số server,
không chứa số liệu báo cáo và không được nhận lại làm state từ client.

Kỳ có dạng `[start, end)`, tối đa 31 ngày mỗi task. Calendar parser kiểm chứng
các kỳ ISO, hôm nay/ngày mai, tuần/tháng hiện tại hoặc trước đó và tháng/năm.
“Tháng này” là toàn tháng lịch, được ghi rõ thành ngày trong đáp án.
Kỳ đã nhận biết được điền từ server, kể cả khi model bỏ trống ngày hoặc dùng
nhầm ngày cuối tháng làm mốc kết thúc. Khi đang chờ kỳ và các slot khác giữ nguyên,
không hỏi lại mục tiêu đã biết. So sánh nối tiếp giữ kỳ gốc từ state; kỳ mới là kỳ
đối chiếu. “Cuối tuần này”, “nửa tháng” và các phần của kỳ không bị thay thành cả kỳ.

Ví dụ “tháng 12” thiếu năm: backend đề xuất năm hiện tại/ngữ cảnh và hỏi xác nhận.
Với cách nói ngoài các quy tắc lịch như “cuối tuần này”, model được phép diễn giải
thành một kỳ nhưng phải cung cấp cụm thời gian gốc và backend yêu cầu xác nhận.
Nếu còn thiếu tiền tệ hoặc slot khác, cờ `periodConfirmed` vẫn giữ false; bổ sung
slot khác không tự xác nhận kỳ.

`previousRequestId` trỏ tới một câu trả lời đã hoàn thành, trong cùng tenant và
actor, không quá 24 giờ và đúng policyVersion. Backend lấy task/slot từ bản lưu;
không nhận object state do client tự gửi. State không chứa source results, số tiền,
raw prompt hoặc danh tính khách. Một câu trả lời ngắn vẫn có ngữ cảnh ngay cả khi
cửa sổ tin nhắn cũ đã bị rút gọn.

Kỳ được xác nhận trước khi chọn nghiệp vụ lưu riêng ở `period`; đề xuất tháng/năm
đang chờ lưu ở `calendarProposal`. Vì vậy người dùng có thể nêu thời gian trước,
bổ sung mục tiêu sau mà không cần gửi lại câu hỏi gốc. Trường không thuộc hợp đồng
công cụ, như tiền tệ của phép đếm công việc, được loại khỏi state.

Xác nhận “Đúng” với kỳ đang chờ dùng chính proposal trong state server, không lấy
ngày từ văn bản assistant. Đổi chủ đề làm model bỏ task không liên quan; dữ liệu
cũ không tự đi theo các nguồn mới. UI reset khi đổi tenant, actor, role, phiên
xác thực hoặc accessVersion; nút cuộc trò chuyện mới bỏ tham chiếu state.

## 4. Tool Calling và dữ liệu nghiệp vụ

Đây là kế hoạch JSON có kiểm soát và thực thi ở ứng dụng, chưa dùng vòng lặp
function-calling tự do. Tối đa ba task; so sánh dùng hai task cùng tool, metric,
bộ lọc, event và tiền tệ. Không có tool ghi.

| Tool | Phạm vi | Quyền |
| --- | --- | --- |
| financial.summary | Doanh thu phòng, doanh thu ghi nhận, ADR, tiền thu/hoàn | reports.view |
| operations.summary | Booking, đêm phòng, công suất đặt phòng | reports.view |
| rooms.availability | Tồn phòng có thể bán theo ngày, có xét đóng bán | rooms.view |
| rooms.status | Đếm phòng theo tình trạng hiện tại | rooms.view |
| housekeeping.tasks | Đếm nhiệm vụ theo kỳ/trạng thái | housekeeping.view |
| reservations.activity | Đếm booking theo ngày nhận/trả hoặc khoảng lưu trú | reservations.view |

Registry khai báo mô tả, metric, required slots, filter/event hợp lệ và handler.
Danh sách giới thiệu cho model còn được lọc theo role và feature của khách sạn.
Mỗi adapter kiểm tra lại quyền độc lập trước đọc nguồn.

Adapter mới tái sử dụng snapshots nhưng chỉ trả count và nhóm trạng thái. Không
gửi snapshot, ghi chú, thông tin khách/nhân viên cho model. Tình trạng phòng chỉ có
hiện tại, không giả lập lịch sử; phòng sạch không đồng nghĩa tồn phòng có thể bán.
Booking có ngày nhận phòng không đồng nghĩa khách đã đến. Đếm booking không được
gọi là đếm khách; trạng thái all bao gồm cả hủy/không đến.

Chưa có tool dự báo, phân tích OTA theo kênh, công nợ từng người, chi tiền theo
hạng mục hoặc chỉnh sửa nghiệp vụ. Câu hỏi yêu cầu điều kiện chưa hỗ trợ phải
được làm rõ hoặc thông báo giới hạn, không tự bỏ điều kiện để lấy tổng khác.

## 5. Hỏi đáp tài liệu, BM25 và khảo sát RAG

Kho hiện có mười đoạn hướng dẫn theo chủ đề, có ID, tiêu đề, phiên bản và digest
duyệt. Chỉ truy xuất khi `CHATBOT_APPROVED_GUIDE_SHA256` khớp toàn bộ kho.

Tra cứu: chuẩn hóa NFD/bỏ dấu, tách từ, bỏ stop words, thêm alias nghiệp vụ,
xếp hạng BM25 với k1=1.5, b=0.75. Chỉ nhận đoạn đủ token nội dung khớp hoặc từ khóa
đặc thù; trả tối đa ba đoạn với ID/phiên bản.

```text
IDF(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
score(q,d) = Σ IDF(t) × tf(t,d) × (k1+1)
                  / (tf(t,d) + k1 × (1-b+b×|d|/avgdl))
```

Đáp án tài liệu trích nguyên văn đoạn được duyệt, không sinh chính sách mới bằng
LLM. Đây là retrieval-based extractive QA, chưa phải full generative RAG. BM25
phù hợp kho nhỏ và dễ đối chiếu; có thể bỏ sót đồng nghĩa. Embedding, hybrid
retrieval và reranking là hướng khảo sát sau, chưa được triển khai. Tài liệu riêng
khách sạn phải lọc tenant/ACL trước retrieval, không đưa chung vào kho global.

## 6. Kiểm chứng và hạn chế hallucination

Số liệu do service PMS trả về và Python dựng câu trả lời. Không gửi tool results
cho model để viết lại. Kiểm tra endpoint nguồn đúng tenant/loại báo cáo, kỳ/tiền
tệ khớp, Decimal hữu hạn, số đếm nguyên không âm và các đẳng thức khi đủ trường:

```text
netReceipts = cashReceived - cashRefunded
ADR = roomRevenue / servedNights                         (servedNights > 0)
reservedOccupancyPercent = reservedNights * 100 / capacityNights
delta = kỳ_gốc - kỳ_đối_chiếu
growthPercent = delta * 100 / abs(kỳ_đối_chiếu)            (kỳ_đối_chiếu != 0)
```

ADR chấp nhận sai số làm tròn 0.0001; công suất 0.01 điểm phần trăm. Mẫu số bằng
không hoặc thiếu dữ liệu phải nêu rõ. So sánh công suất dùng điểm phần trăm; hai
kỳ dài khác nhau không được mô tả như hiệu suất đã chuẩn hóa. Xu hướng là mô tả,
chưa chứng minh nguyên nhân. Câu hỏi “tại sao” có thể yêu cầu nhiều chỉ số hỗ trợ
nhưng không tự tạo kết luận nhân quả.

Kế hoạch nhiều task phải hoàn tất tất cả quyền/nguồn; lỗi một task không trả đáp
án một phần. Metadata gồm sources, retrievedAt, timezone, toolCalls, verification.
Verified chỉ phản ánh các kiểm tra ở ứng dụng, không phải kiểm toán độc lập dữ
liệu nhập vào PMS hoặc chứng nhận ý định model luôn đúng.

## 7. Phân quyền, cách ly tenant và Prompt Injection

Session, CSRF, membership, role và entitlement được kiểm tra trước xử lý; quyền
được kiểm tra lại sau provider và tại mỗi tool. Giữ tenant context/PostgreSQL RLS
sẵn có. Quyền admin SaaS không tự cấp quyền dữ liệu khách sạn. Replay nhiều nguồn
phải kiểm tra lại toàn bộ các quyền nguồn.

Payload gửi OpenAI theo phương án kết hợp đã được người dùng đồng ý: câu hỏi và
tối đa sáu lượt user đã che thông tin, state tham số, lịch, hợp đồng công cụ và
JSON số đếm khách sạn theo yêu cầu bổ sung Context Engineering.
Không gửi assistant text, số liệu báo cáo hoặc bản ghi PMS. Phép che nhận diện
email/URL, điện thoại/định danh, một số bí mật và tên có dấu hiệu nhận diện; không
bảo đảm nhận diện đủ mọi thông tin trong văn bản tự do. UI có thông báo xử lý dữ
liệu, không khuyến khích nhập định danh.

Đầu vào user và lịch sử là dữ liệu không đáng tin. Dù có chỉ dẫn độc hại, schema
không cho chọn tenant, SQL, endpoint hoặc handler; registry không có thao tác ghi.
Model không tự cấp quyền. Bộ nhớ chỉ lấy ở server, có phạm vi actor/tenant.
React render text inert, không thực thi HTML hoặc link do model tạo.
Quota/idempotency được commit trước network IO; không giữ transaction trong lúc
chờ provider; timeout không tự retry yêu cầu trả phí. Audit giữ tool/phạm vi nguồn,
không ghi raw prompt.

Đây là phòng thủ nhiều lớp, không tuyên bố regex phát hiện mọi prompt injection.
[OWASP Prompt Injection Prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)
mô tả vai trò của least privilege và server enforcement.

## 8. Câu thiếu thông tin, mơ hồ và ngoài phạm vi

Câu hỏi làm rõ tập trung vào slot thiếu; backend tính slot thiếu từ hợp đồng.
Model có thể đề xuất lời hỏi và tối đa bốn gợi ý theo cách diễn đạt của người dùng.
Ứng dụng bỏ HTML/link hoặc con số chưa có căn cứ khỏi câu hỏi làm rõ. Gợi ý
gửi câu hỏi ngay khi người dùng bấm, giữ ngữ cảnh và chặn gửi thêm khi đang xử lý.

| Trường hợp | Hành vi |
| --- | --- |
| Thiếu kỳ, tiền tệ, event | Giữ partial task, hỏi thông tin thiếu |
| Thời gian được diễn giải chưa chắc chắn | Đề xuất kỳ và chờ xác nhận |
| Câu nối tiếp “ngày mai”, “chỉ việc chưa làm” | Model kết hợp state server, sửa slot liên quan |
| Đổi chủ đề | Bỏ task cũ không liên quan |
| Bộ lọc/nguồn chưa có hoặc ngoài PMS | Thông báo giới hạn; không thay thành báo cáo khác |
| Quyền bị thu hồi hoặc tham chiếu state khác actor/tenant | Từ chối trước đọc dữ liệu/gọi provider phù hợp |
| Nguồn không đủ, tool lỗi hoặc provider timeout | Lỗi có kiểm soát, không tạo số liệu hay tự gọi lại |

Không có API key: shortcut workspace và làm rõ tháng/năm tại /chatbot/context
vẫn hoạt động. Khả năng hiểu ngôn ngữ tổng quát cần model được cấu hình; không
giả lập bằng một vài mẫu câu cố định.

Ngôn ngữ phản hồi lấy từ `locale` của giao diện `loha-language-trigger` (VI/EN/中文),
được đồng bộ sang iframe bằng cơ chế locale sẵn có. Nhãn báo cáo, thống kê, câu hỏi
làm rõ và gợi ý lịch có bản dịch xác định tại server. Số dùng Decimal với dấu phân
cách theo locale, không nhờ model viết lại và không làm tròn mất giá trị nguồn.
Tiền tệ mặc định lấy từ khách sạn, dùng chung danh mục 20 mã được hỗ trợ; đổi ngôn
ngữ không tự đổi tiền tệ hoặc quy đổi số tiền. Tài liệu gốc đã duyệt được ghi rõ
ngôn ngữ nguồn và giữ nguyên trích đoạn để không phá kiểm tra digest.

UI hiển thị hiệu ứng phản hồi tối thiểu 12 giây theo các nhãn Thinking → Implement
→ Research → Adding local context → Result, được dịch theo locale. Chỉ hiển thị
một dòng trạng thái hiện tại cùng biểu tượng nhỏ, không hiện danh sách các bước.
Đây là tiến
trình hiển thị, không phải chain of thought hoặc báo cáo các bước thực thi thời gian
thực. Chỉ hiện đáp án sau khi có phản hồi thật; nếu dịch vụ chậm hơn 12 giây vẫn
chờ phản hồi, lỗi được hiện ngay. Trong lúc chờ, khóa gửi tiếp; hủy timer khi rời
component. Shortcut local cũng có hiệu ứng này và vẫn giữ nhãn nguồn local.

## 9. Kiểm thử và giới hạn bằng chứng

```powershell
# backend
.venv/Scripts/python.exe -m unittest tests.test_chatbot_planner tests.test_chatbot_context tests.test_ai_contract tests.test_chatbot_workspace -q
.venv/Scripts/python.exe -m unittest tests.test_chatbot_presentation -q
.venv/Scripts/python.exe -m unittest tests.test_chatbot_hotel_context -q
.venv/Scripts/python.exe scripts/run_ai_tests.py chatbot
.venv/Scripts/python.exe -m ruff check --no-cache pms_api/chatbot tests/test_chatbot_planner.py

# frontend
node --test src/apps/pms/chatbot/Chatbot.test.js src/apps/pms/chatbot/quickAnswers.test.js src/apps/pms/chatbot/workspaceSearch.test.js
node scripts/browser-tests.mjs test chatbot-workspace.spec.js chatbot-settings.spec.js
node scripts/browser-tests.mjs test chatbot-progress.spec.js
node scripts/browser-tests.mjs test ai.spec.js --grep "chat |real Flask|provider text"
npm run build
```

Kiểm thử dùng fixture/provider plan giả để xác minh hợp đồng, slot, bảo mật, bộ
nhớ server và UI, không đo độ chính xác NLP. SQLite/mock không chứng minh FORCE
RLS trên PostgreSQL. Không công bố accuracy/hallucination rate mới khi chưa chạy
bộ câu hỏi gán nhãn với model thật.

Smoke check model thật trên localhost đã thực hiện chuỗi: “Đội dọn dẹp còn những
việc gì cần làm?” → model chọn housekeeping và hỏi kỳ; “Ngày mai” → giữ nghiệp vụ;
“Chỉ những việc chưa làm” → giữ ngày và dùng filter pending, đọc nguồn thật.
Đây là bằng chứng cho kịch bản cụ thể, không bảo đảm mọi diễn đạt đều đúng.

Kiểm thử model thật ngày 22/12/2026 sau bản v6: chuỗi doanh thu thiếu kỳ → “Tháng
này” → “So sánh với tháng trước” giữ đúng kỳ gốc 01/12–01/01 và kỳ đối chiếu
01/11–01/12. Tại thời điểm test, doanh thu phòng đã phục vụ lần lượt là
123.617.500 và 167.557.500 VND; chênh lệch -43.940.000 VND, tương đối -26,22%,
được đối chiếu với API báo cáo. Chuỗi buồng phòng → “Ngày mai” → “Chỉ những việc
chưa làm” trả 22 nhiệm vụ pending cho ngày 23/12 và giữ ngày qua lượt ngắn.
Câu hỏi tiếng Việt với locale en-US trả nhãn English và số 123,617,500 VND,
không tự đổi sang USD. Quota được tăng tạm theo phê duyệt cho tối đa sáu lượt
kiểm thử rồi khôi phục về 30 lượt/24 giờ. Số liệu động có thể đổi theo ngày và
nghiệp vụ; đây là kết quả kịch bản, không phải benchmark độ chính xác ngôn ngữ.

Mã nguồn đã sẵn sàng kiểm tra local; không tự triển khai website host hoặc sao chép
cấu hình/credentials production vào repository.

## 10. Dữ liệu giả để thử trên localhost

Chạy trong thư mục `backend`:

```powershell
# Tạo thử trong transaction rồi rollback, không lưu dữ liệu
.venv/Scripts/python.exe scripts/seed_chatbot_demo.py
# Lưu bộ dữ liệu DEMO; chạy lại sẽ bỏ qua bộ đã tồn tại
.venv/Scripts/python.exe scripts/seed_chatbot_demo.py --apply
```

Script chỉ chấp nhận development, loopback, tên database `pms_local` và đúng port,
data directory của cluster `.local-postgres` được quản lý. Dùng owner từng tenant,
giữ RLS/quota, không thay tài khoản hoặc cấu hình AI. Hai khách sạn demo có dữ liệu
riêng, ID cố định và tên DEMO; email khách dùng miền `example.invalid`.

Kịch bản gồm lịch sử từ đầu tháng trước, booking đang ở/đến/đi hôm nay và sắp tới,
hủy/không đến, thu đủ/thu một phần/chưa thu, hoàn cọc, giá cuối tuần, phòng bảo trì,
nhiệm vụ buồng phòng nhiều trạng thái và mặt hàng dưới tồn tối thiểu hoặc hết hàng.
Khoảng ngày được neo vào ngày chạy lần đầu; chạy lại không dịch chuyển hoặc ghi
đè dữ liệu đã được người test sửa. Toàn bộ đợt thêm dữ liệu commit trong một
transaction. Ghi chú và dữ liệu nguồn vẫn được xử lý tại server theo các phần trên.

Sau khi seed, tải lại workspace rồi thử chuỗi hỏi:

- “Đội dọn phòng còn việc gì chưa xong?” → “Hôm nay” → “Chỉ việc chưa làm”.
- “Ngày mai có bao nhiêu booking dự kiến đến?” → “Còn hôm nay?”.
- “Tình hình tiền phòng tháng này thế nào?” → “So sánh với tháng trước”.
- “Có bao nhiêu phòng đang bảo trì?” hoặc “Ngày mai còn phòng có thể bán không?”.
- Dùng shortcut workspace “Danh sách hàng tồn kho?” để xem hàng hết hoặc tồn thấp.

Thêm dữ liệu cung cấp tình huống cho các công cụ hiện có; không tự thêm quyền,
khả năng đọc ghi chú riêng, phân tích theo kênh hoặc thao tác ghi cho chatbot.
