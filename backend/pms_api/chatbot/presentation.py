"""Deterministic display text and exact Decimal formatting; never translate numbers with AI."""

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal

LOCALE = ContextVar("chatbot_locale", default="vi")
VI_STATUS = {
    "pending": "Chờ xử lý",
    "in_progress": "Đang thực hiện",
    "inspection": "Chờ kiểm tra",
    "completed": "Hoàn thành",
    "cancelled": "Đã hủy",
    "clean": "Sạch",
    "dirty": "Bẩn",
    "maintenance": "Bảo trì",
    "CONFIRMED": "Đã xác nhận",
    "IN_HOUSE": "Đang lưu trú",
    "CHECKED_OUT": "Đã trả phòng",
    "CANCELLED": "Đã hủy",
    "NO_SHOW": "Không đến",
}
TEXT = {
    "Tra cứu theo khách hoặc phòng hiện hỗ trợ thông tin lưu trú. Vui lòng chọn câu hỏi về khách, phòng và ngày nhận/trả.": (
        "Guest or room lookup currently supports stay details. Please ask about guests, assigned rooms and check-in/check-out dates.",
        "按客人或房间查询目前支持住宿信息。请查询客人、分配的房间及入住和退房日期。",
    ),
    "Thông tin lưu trú theo đặt phòng:": ("Stay details by reservation:", "按预订显示住宿信息："),
    "Khách: {names}. Nhận phòng: {start}; trả phòng: {end}. Trạng thái: {status}.": (
        "Guests: {names}. Check-in: {start}; check-out: {end}. Status: {status}.",
        "客人：{names}。入住：{start}；退房：{end}。状态：{status}。",
    ),
    "Phòng {room}: từ {start} đến {end} (không gồm ngày trả phòng).": (
        "Room {room}: from {start} to {end} (check-out date excluded).",
        "房间 {room}：{start} 至 {end}（不含退房日）。",
    ),
    "Chưa có phòng được phân cho đặt phòng này.": (
        "No room has been assigned to this reservation.",
        "此预订尚未分配房间。",
    ),
    "Không có đặt phòng phù hợp với điều kiện tra cứu. Bạn có thể kiểm tra lại tên khách, phòng hoặc khoảng thời gian.": (
        "No reservation matches these criteria. Please check the guest name, room or date range.",
        "没有符合条件的预订。请核对客人姓名、房间或日期范围。",
    ),
    "Đang hiển thị {shown}/{total} đặt phòng. Hãy bổ sung tên khách, số phòng hoặc kỳ để thu hẹp kết quả.": (
        "Showing {shown}/{total} reservations. Add a guest name, room or period to narrow the results.",
        "显示 {shown}/{total} 条预订。请补充客人姓名、房间或日期范围以缩小结果。",
    ),
    "Bạn cho biết tên đầy đủ của khách hoặc số phòng cần tra cứu?": (
        "What is the guest's full name or the room to look up?",
        "请提供要查询的客人全名或房间号。",
    ),
    "Doanh thu phòng đã phục vụ": ("Room revenue from served nights", "已服务间夜的客房收入"),
    "Doanh thu đã ghi nhận": ("Realized revenue", "已实现收入"),
    "Tiền đã thu": ("Cash received", "已收款"),
    "Tiền đã hoàn": ("Cash refunded", "已退款"),
    "Thu ròng": ("Net receipts", "净收款"),
    "Đêm phòng đã phục vụ": ("Served room nights", "已服务间夜"),
    "Số booking có lưu trú trong kỳ": ("Bookings with stays in the period", "期间有入住的预订数"),
    "Đêm phòng đã đặt": ("Reserved room nights", "已预订间夜"),
    "Khả năng phục vụ (đêm phòng)": ("Capacity (room nights)", "可服务容量（间夜）"),
    "Công suất đặt phòng": ("Reserved occupancy", "预订入住率"),
    "booking": ("bookings", "笔预订"),
    "đêm phòng": ("room nights", "间夜"),
    "điểm phần trăm": ("percentage points", "个百分点"),
    "Trợ lý chỉ đọc dữ liệu khách sạn đang đăng nhập theo quyền. Không thay đổi nghiệp vụ, truy cập khách sạn khác hoặc chạy SQL.": (
        "The assistant reads the current hotel's data within your permissions. It cannot change records, access another hotel or run SQL.",
        "助手仅按您的权限读取当前酒店的数据，不能修改业务记录、访问其他酒店或运行 SQL。",
    ),
    "Chưa có công cụ phù hợp để trả lời yêu cầu này. Bạn muốn hỏi về báo cáo, đặt phòng, phòng trống, tình trạng phòng, buồng phòng hay hướng dẫn nghiệp vụ?": (
        "No available tool supports this request. Would you like help with reports, reservations, availability, room conditions, housekeeping or business guides?",
        "现有工具暂不支持此请求。您想查询报表、预订、可售房量、房间状态、客房清洁还是业务指南？",
    ),
    "Chưa có tài liệu được duyệt cho câu hỏi này. Vui lòng chọn một nghiệp vụ cụ thể.": (
        "No approved reference is available for this question. Please choose a specific business process.",
        "此问题暂无已审核的参考资料，请选择具体业务。",
    ),
    "Tài liệu gốc đã duyệt (Tiếng Việt):": (
        "Approved original reference (Vietnamese):",
        "已审核的原始资料（越南语）：",
    ),
    "Bạn đang muốn hỏi là tháng {month} năm {year}? Vui lòng xác nhận hoặc cho biết năm khác.": (
        "Do you mean month {month} of {year}? Please confirm or specify another year.",
        "您是想查询 {year} 年 {month} 月吗？请确认或提供其他年份。",
    ),
    "Bạn muốn hỏi tháng {month} năm nào?": (
        "Which year do you mean for month {month}?",
        "您想查询哪一年的 {month} 月？",
    ),
    "Tháng {month} năm {year}": ("Month {month} of {year}", "{year} 年 {month} 月"),
    "Không, tôi muốn năm khác": ("No, a different year", "不是，我想查询其他年份"),
    "Bạn muốn xem kỳ nào? Có thể chọn hôm nay, tuần này, tháng này, tháng trước hoặc hai ngày YYYY-MM-DD (ngày kết thúc không bao gồm). Mỗi kỳ tối đa 31 ngày.": (
        "Which period would you like? Choose today, this week, this month, last month or two YYYY-MM-DD dates (end exclusive). Each period is limited to 31 days.",
        "您想查询哪个期间？可选择今天、本周、本月、上月或两个 YYYY-MM-DD 日期（不含结束日），每个期间最多 31 天。",
    ),
    "Bạn muốn xem doanh thu, thu/hoàn tiền, công suất đặt phòng, booking hay phòng trống?": (
        "Would you like revenue, receipts/refunds, reserved occupancy, bookings or room availability?",
        "您想查询收入、收退款、预订入住率、预订数量还是可售房量？",
    ),
    "Bạn muốn xem bằng một tiền tệ nào, ví dụ VND hoặc USD? Không cộng các đồng tiền.": (
        "Which single currency would you like, for example VND or USD? Currencies are not combined.",
        "您想使用哪一种货币，例如 VND 或 USD？不同货币不会合并计算。",
    ),
    "Bạn muốn lấy kỳ nào làm kỳ gốc để so sánh với tháng trước?": (
        "Which base period should be compared with last month?",
        "您想用哪个基准期间与上月比较？",
    ),
    "Bạn muốn so sánh với kỳ nào: tháng trước hay kỳ trước?": (
        "Which comparison period: last month or the previous period?",
        "您想与上月还是上一期间比较？",
    ),
    "Công cụ hiện hỗ trợ số liệu tổng hợp toàn khách sạn, chưa hỗ trợ bộ lọc/kênh hoặc chỉ số bạn vừa yêu cầu. Vui lòng chọn một câu hỏi tổng hợp.": (
        "The tools support hotel-wide totals, but not the requested filter, channel or metric. Please choose an aggregate question.",
        "工具支持全酒店汇总，但暂不支持您指定的筛选条件、渠道或指标，请选择汇总查询。",
    ),
    "So sánh hiện hỗ trợ báo cáo doanh thu, thu/hoàn tiền và vận hành. Với phòng trống, vui lòng chọn một khoảng ngày.": (
        "Comparison supports revenue, receipts/refunds and operations. For room availability, please choose one date range.",
        "目前可比较收入、收退款和运营报表。查询可售房量时，请选择一个日期范围。",
    ),
    "Câu hỏi nằm ngoài phạm vi dữ liệu và tài liệu PMS hiện hỗ trợ. Bạn có thể hỏi doanh thu, công suất đặt phòng, booking, thu/hoàn tiền, phòng trống hoặc hướng dẫn nghiệp vụ.": (
        "This is outside the supported PMS data and references. You can ask about revenue, reserved occupancy, bookings, receipts/refunds, room availability or business guides.",
        "此问题超出现有 PMS 数据及资料范围。您可以查询收入、预订入住率、预订、收退款、可售房量或业务指南。",
    ),
    "Câu hỏi chưa đủ rõ hoặc ngoài phạm vi hỗ trợ. Vui lòng chọn một nghiệp vụ PMS; không nhập thông tin định danh khách.": (
        "The request is unclear or outside the supported scope. Please choose a PMS business process and avoid guest identifiers.",
        "请求不够明确或超出支持范围。请选择 PMS 业务，并避免输入客人身份信息。",
    ),
    "Doanh thu bao nhiêu?": ("How much revenue?", "收入是多少？"),
    "Công suất đặt phòng thế nào?": ("What is the reserved occupancy?", "预订入住率是多少？"),
    "Hôm nay còn bao nhiêu phòng trống?": (
        "How many rooms are available today?",
        "今天还有多少间可售房？",
    ),
    "Tháng này": ("This month", "本月"),
    "Hôm nay": ("Today", "今天"),
    "Ngày mai": ("Tomorrow", "明天"),
    "Booking nhận phòng": ("Arriving bookings", "到店预订"),
    "Booking trả phòng": ("Departing bookings", "离店预订"),
    "Booking có lưu trú": ("Bookings with stays", "期间有入住的预订"),
    "Tháng trước": ("Last month", "上月"),
    "Tuần này": ("This week", "本周"),
    "So sánh với tháng trước": ("Compare with last month", "与上月比较"),
    "So sánh với kỳ trước": ("Compare with the previous period", "与上一期间比较"),
    "Ngày {day}: có thể bán {count} phòng.": (
        "{day}: {count} rooms available to sell.",
        "{day}：有 {count} 间可售房。",
    ),
    "Nguồn tồn phòng chưa có dữ liệu cho khoảng ngày này.": (
        "No availability data is available for this range.",
        "此日期范围暂无可售房量数据。",
    ),
    "Nguồn báo cáo chưa đủ dữ liệu để kết luận.": (
        "The report does not contain enough data for a conclusion.",
        "报表数据不足，无法得出结论。",
    ),
    "Chưa đủ dữ liệu khả năng phục vụ để tính công suất. Không thay mẫu số bằng một giá trị giả định.": (
        "Capacity data is insufficient to calculate occupancy. No assumed denominator is used.",
        "容量数据不足，无法计算入住率，不会使用假设的分母。",
    ),
    "Kỳ {start} → {end} (không bao gồm ngày kết thúc), {currency}; cơ sở tiền tệ gốc.": (
        "Period {start} → {end} (end exclusive), {currency}; original-currency basis.",
        "期间 {start} → {end}（不含结束日），{currency}；按原币统计。",
    ),
    "Chưa đủ dữ liệu khả năng phục vụ để tính công suất.": (
        "Capacity data is insufficient to calculate occupancy.",
        "容量数据不足，无法计算入住率。",
    ),
    "Kỳ {start} → {end} (không gồm ngày kết thúc). ": (
        "Period {start} → {end} (end exclusive). ",
        "期间 {start} → {end}（不含结束日）。",
    ),
    "Hiện tại. ": ("Current status. ", "当前状态。"),
    "Có {count} {label}.": ("There are {count} {label}.", "共有 {count} {label}。"),
    " Trạng thái: {status}.": (" Status: {status}.", "状态：{status}。"),
    "nhiệm vụ buồng phòng": ("housekeeping tasks", "项客房清洁任务"),
    "phòng theo tình trạng hiện tại": ("rooms by current condition", "间按当前状态统计的房间"),
    "booking có ngày nhận phòng trong kỳ": (
        "bookings with check-in dates in the period",
        "笔在此期间办理入住的预订",
    ),
    "booking có ngày trả phòng trong kỳ": (
        "bookings with check-out dates in the period",
        "笔在此期间退房的预订",
    ),
    "booking có khoảng lưu trú giao với kỳ": (
        "bookings with stays overlapping the period",
        "笔住宿时间与此期间重叠的预订",
    ),
    "pending": ("Pending", "待处理"),
    "in_progress": ("In progress", "处理中"),
    "inspection": ("Awaiting inspection", "待检查"),
    "completed": ("Completed", "已完成"),
    "cancelled": ("Cancelled", "已取消"),
    "clean": ("Clean", "干净"),
    "dirty": ("Dirty", "待清洁"),
    "maintenance": ("Maintenance", "维修中"),
    "CONFIRMED": ("Confirmed", "已确认"),
    "IN_HOUSE": ("In house", "入住中"),
    "CHECKED_OUT": ("Checked out", "已退房"),
    "CANCELLED": ("Cancelled", "已取消"),
    "NO_SHOW": ("No show", "未到店"),
    "Một trong hai kỳ chưa đủ dữ liệu để so sánh.": (
        "One of the periods has insufficient data for comparison.",
        "其中一个期间的数据不足，无法比较。",
    ),
    "Kỳ gốc:": ("Base period:", "基准期间："),
    "Kỳ đối chiếu:": ("Comparison period:", "对比期间："),
    "Chênh lệch {label} (kỳ gốc − kỳ đối chiếu): {delta} {unit}.": (
        "Difference in {label} (base − comparison): {delta} {unit}.",
        "{label}差额（基准 − 对比）：{delta} {unit}。",
    ),
    "Thay đổi tương đối: {growth}%.": ("Relative change: {growth}%.", "相对变化：{growth}%。"),
    "Kỳ đối chiếu bằng 0 nên không tính tỷ lệ thay đổi.": (
        "The comparison value is zero, so a percentage change is not calculated.",
        "对比值为零，因此不计算变化百分比。",
    ),
    "Đối chiếu tổng của hai kỳ; số ngày có thể khác nhau. Đây là mô tả dữ liệu, chưa xác định nguyên nhân.": (
        "These are period totals; the number of days may differ. This describes the data and does not establish causes.",
        "以上为两个期间的汇总，天数可能不同。这仅描述数据，不代表已确定原因。",
    ),
    "Chưa đủ khả năng phục vụ để so sánh xu hướng công suất giữa hai nửa kỳ.": (
        "Capacity data is insufficient to compare occupancy between the two halves.",
        "容量数据不足，无法比较前后半段的入住率。",
    ),
    "Công suất đặt phòng có trọng số theo khả năng phục vụ": (
        "Reserved occupancy weighted by capacity",
        "按容量加权的预订入住率",
    ),
    " bình quân/ngày": (" daily average", "日均值"),
    "tăng": ("increased", "上升"),
    "giảm": ("decreased", "下降"),
    "không đổi": ("unchanged", "不变"),
    "{label}: nửa đầu kỳ {first} {unit}; nửa sau kỳ {second} {unit} ({trend}). So sánh mô tả dữ liệu, chưa xác định nguyên nhân.": (
        "{label}: first half {first} {unit}; second half {second} {unit} ({trend}). This describes the data and does not establish causes.",
        "{label}：前半段 {first} {unit}；后半段 {second} {unit}（{trend}）。此比较仅描述数据，不代表已确定原因。",
    ),
    "Nguồn tình trạng phòng chỉ hỗ trợ hiện tại. Bạn muốn xem tình trạng hiện tại hay tồn phòng có thể bán theo ngày?": (
        "Room-condition data is current-only. Would you like current conditions or daily bookable availability?",
        "房间状态仅支持查询当前数据。您想查询当前状态还是按日期查询可售房量？",
    ),
    "Tôi hiểu khoảng thời gian bạn yêu cầu là {periods}. Bạn xác nhận cách hiểu này?": (
        "I understood the requested period as {periods}. Is that correct?",
        "我理解您要查询的期间是 {periods}。请确认是否正确？",
    ),
    "{start} → {end} (không gồm ngày kết thúc)": (
        "{start} → {end} (end exclusive)",
        "{start} → {end}（不含结束日）",
    ),
    "Đúng": ("Yes", "是的"),
    "Không, tôi muốn đổi khoảng thời gian": ("No, change the period", "不，我想更改期间"),
    "khoảng thời gian": ("the date range", "日期范围"),
    "tiền tệ": ("the currency", "货币"),
    "booking đến, đi hay có lưu trú": (
        "arrivals, departures or overlapping stays",
        "到店、离店或重叠住宿",
    ),
    "nghiệp vụ hoặc chỉ số muốn xem": ("the business goal or metric", "业务目标或指标"),
    "hai kỳ cần so sánh": ("the two periods to compare", "要比较的两个期间"),
    "một chỉ số chung cho hai kỳ": ("one common metric for both periods", "两个期间的同一指标"),
    "Bạn vui lòng bổ sung {missing}?": ("Please provide {missing}.", "请提供{missing}。"),
    "Bạn có thể làm rõ yêu cầu nghiệp vụ này?": (
        "Could you clarify this business request?",
        "请进一步说明您的业务请求。",
    ),
}


@contextmanager
def presentation(locale="vi"):
    token = LOCALE.set(locale if locale in {"vi", "en-US", "zh-CN"} else "vi")
    try:
        yield
    finally:
        LOCALE.reset(token)


def tx(source, **values):
    locale = LOCALE.get()
    pair = TEXT.get(source)
    template = (
        pair[0 if locale == "en-US" else 1]
        if pair and locale != "vi"
        else VI_STATUS.get(source, source)
    )
    return template.format(**values)


def number(value):
    """Locale separators without binary floats, rounding or currency conversion."""
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValueError("nonfinite_display_value")
    integer, _, fraction = format(abs(amount), "f").partition(".")
    fraction = fraction.rstrip("0")
    grouping, decimal = (".", ",") if LOCALE.get() == "vi" else (",", ".")
    groups = []
    while integer:
        groups.insert(0, integer[-3:])
        integer = integer[:-3]
    return (
        ("-" if amount < 0 else "")
        + grouping.join(groups)
        + (decimal + fraction if fraction else "")
    )
