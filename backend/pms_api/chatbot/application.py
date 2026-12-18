"""Intent routing and grounded answers; model output never becomes executable code."""

from decimal import ROUND_HALF_UP, Decimal

from .knowledge import retrieve
from .tools import read_report

LABELS = {
    "roomRevenue": "Doanh thu phòng đã phục vụ",
    "realizedRevenue": "Doanh thu đã ghi nhận",
    "cashReceived": "Tiền đã thu",
    "cashRefunded": "Tiền đã hoàn",
    "netReceipts": "Thu ròng",
    "adr": "ADR",
    "servedNights": "Đêm phòng đã phục vụ",
    "bookings": "Số booking có lưu trú trong kỳ",
    "reservedNights": "Đêm phòng đã đặt",
    "capacityNights": "Khả năng phục vụ (đêm phòng)",
    "reservedOccupancyPercent": "Công suất đặt phòng",
}


def resolve(tenant_id, plan, *, guide_digest=None, report_reader=None):
    intent = plan["intent"]
    envelope = {"intent": intent, "sources": [], "requiredAction": None}
    if intent == "deny":
        return {
            **envelope,
            "content": "Trợ lý chỉ đọc dữ liệu khách sạn đang đăng nhập theo quyền. Không thay đổi nghiệp vụ, truy cập khách sạn khác hoặc chạy SQL.",
        }
    if intent == "documentation":
        doc = retrieve(plan["topic"], approved_digest=guide_digest)
        if not doc:
            return {
                **envelope,
                "content": "Chưa có tài liệu được duyệt cho câu hỏi này. Vui lòng chọn một nghiệp vụ cụ thể.",
            }
        return {
            **envelope,
            "content": doc["content"] + f"\nNguồn: {doc['id']}",
            "sources": [{k: doc[k] for k in ("id", "title", "version")}],
            "guideDigest": guide_digest,
        }
    if intent == "clarify":
        return {
            **envelope,
            "content": "Vui lòng nêu chỉ số, hai ngày dạng YYYY-MM-DD (ngày kết thúc không bao gồm) và một tiền tệ, ví dụ VND. Mỗi kỳ tối đa 31 ngày. Không nhập thông tin định danh khách.",
        }
    report = (report_reader or read_report)(tenant_id, plan)
    keys = (
        ("cashReceived", "cashRefunded", "netReceipts")
        if plan["metric"] == "payments"
        else ("roomRevenue", "realizedRevenue", "adr", "servedNights")
    )
    if plan["metric"] == "occupancy":
        keys = ("reservedNights", "capacityNights", "reservedOccupancyPercent")
    if plan["metric"] == "bookings":
        keys = ("bookings", "reservedNights")
    if plan["metric"] == "operations":
        keys = ("bookings", "reservedNights", "capacityNights", "reservedOccupancyPercent")
    values = report["values"]
    if not report["rows"] or not any(values.get(key) is not None for key in keys):
        return {
            **envelope,
            "content": "Nguồn báo cáo chưa đủ dữ liệu để kết luận.",
            "requiredAction": "reports.view",
        }
    if (
        plan["metric"] == "occupancy"
        and values.get("reservedOccupancyPercent") in (None, "unknown")
    ):
        return {
            **envelope,
            "content": "Chưa đủ dữ liệu khả năng phục vụ để tính công suất. Không thay mẫu số bằng một giá trị giả định.",
            "requiredAction": "reports.view",
        }
    if intent == "summary":
        keys = tuple(LABELS)
    lines = [
        f"Kỳ {report['start']} → {report['end']} (không bao gồm ngày kết thúc), {report['currency']}; cơ sở tiền tệ gốc."
    ]
    for key in keys:
        if key == "reservedOccupancyPercent" and values.get(key) == "unknown":
            lines.append("Chưa đủ dữ liệu khả năng phục vụ để tính công suất.")
            continue
        if values.get(key) is not None:
            unit = (
                "%"
                if key == "reservedOccupancyPercent"
                else "booking"
                if key == "bookings"
                else "đêm phòng"
                if key in {"servedNights", "reservedNights", "capacityNights"}
                else report["currency"]
            )
            lines.append(f"{LABELS[key]}: {report['values'][key]} {unit}.")
    series = report.get("series", [])
    if intent == "summary" and len(series) >= 2:
        lines.extend(summary_lines(plan["metric"], series, report["currency"]))
    return {
        **envelope,
        "content": "\n".join(lines),
        "sources": [{k: report[k] for k in ("source", "start", "end", "currency", "asOf")}],
        "requiredAction": "reports.view",
    }


def summary_lines(metric, series, currency):
    """Compare source-backed halves; weighted occupancy and explicit daily units."""
    ordered = sorted(series, key=lambda row: row["date"])
    halves = (ordered[: len(ordered) // 2], ordered[len(ordered) // 2 :])
    if any(not half for half in halves):
        return []
    if metric == "occupancy":
        if not all("reservedNights" in row and "capacityNights" in row for row in series):
            return []
        capacities = [sum(Decimal(row["capacityNights"]) for row in half) for half in halves]
        if any(value <= 0 for value in capacities):
            return ["Chưa đủ khả năng phục vụ để so sánh xu hướng công suất giữa hai nửa kỳ."]
        averages = [
            sum(Decimal(row["reservedNights"]) for row in half) * 100 / capacity
            for half, capacity in zip(halves, capacities)
        ]
        label, unit = "Công suất đặt phòng có trọng số theo khả năng phục vụ", "%"
    else:
        key = (
            "reservedNights"
            if metric in {"bookings", "operations"}
            else "netReceipts"
            if metric == "payments"
            else "roomRevenue"
        )
        if not all(key in row for row in series):
            return []
        averages = [
            sum((Decimal(row[key]) for row in half), Decimal(0)) / len(half) for half in halves
        ]
        label = LABELS[key] + " bình quân/ngày"
        unit = "đêm phòng" if key == "reservedNights" else currency
    first, second = [
        value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP) for value in averages
    ]
    trend = "tăng" if second > first else "giảm" if second < first else "không đổi"
    return [
        f"{label}: nửa đầu kỳ {first} {unit}; nửa sau kỳ {second} {unit} ({trend}). So sánh mô tả dữ liệu, chưa xác định nguyên nhân."
    ]
