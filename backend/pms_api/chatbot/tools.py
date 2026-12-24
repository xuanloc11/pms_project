"""Read-only report adapter. Identity comes exclusively from the authenticated host."""

from urllib.parse import urlencode

from pms_api.ports import runtime
from pms_api.security import require_tenant

MONEY_KEYS = (
    "roomRevenue",
    "realizedRevenue",
    "cashReceived",
    "cashRefunded",
    "netReceipts",
    "adr",
)

# Closed registry. No endpoint, tenant, permission or handler is supplied by an LLM.
TOOL_REGISTRY = {
    "financial.summary": {
        "description": "Doanh thu, ADR và thu/hoàn theo một đồng tiền gốc",
        "metrics": ("revenue", "payments"),
        "permission": "reports.view",
        "required": ("start", "end", "currency"),
        "handler": "read_report",
    },
    "operations.summary": {
        "description": "Booking, đêm phòng và công suất đặt phòng",
        "metrics": ("occupancy", "bookings", "operations"),
        "permission": "reports.view",
        "required": ("start", "end", "currency"),
        "handler": "read_report",
    },
    "rooms.availability": {
        "description": "Tồn phòng có thể bán theo ngày, có xét đóng bán",
        "metrics": ("availability",),
        "permission": "rooms.view",
        "required": ("start", "end"),
        "handler": "read_availability",
    },
    "rooms.status": {
        "description": "Đếm phòng theo tình trạng hiện tại: sạch, bẩn, chờ kiểm tra, bảo trì. Không phải tồn phòng có thể bán và không có lịch sử tình trạng.",
        "metrics": ("room_status",),
        "permission": "rooms.view",
        "required": (),
        "handler": "read_operational",
        "currentOnly": True,
        "filters": ("all", "clean", "dirty", "inspection", "maintenance"),
    },
    "housekeeping.tasks": {
        "description": "Thống kê số nhiệm vụ buồng phòng trong kỳ và trạng thái, không trả tên nhân viên hoặc ghi chú.",
        "metrics": ("housekeeping",),
        "permission": "housekeeping.view",
        "required": ("start", "end"),
        "handler": "read_operational",
        "filters": ("all", "pending", "in_progress", "inspection", "completed", "cancelled"),
    },
    "reservations.activity": {
        "description": "Đếm booking có ngày nhận phòng, ngày trả phòng hoặc khoảng lưu trú trong kỳ, lọc trạng thái. Muốn dự kiến đến phải chọn CONFIRMED, dự kiến đi chọn IN_HOUSE. all bao gồm cả hủy/không đến. Đây là số booking, không phải số khách.",
        "metrics": ("reservation_activity",),
        "permission": "reservations.view",
        "required": ("start", "end", "event"),
        "handler": "read_operational",
        "events": ("arrival", "departure", "stay"),
        "filters": ("all", "CONFIRMED", "IN_HOUSE", "CHECKED_OUT", "CANCELLED", "NO_SHOW"),
    },
    "reservations.details": {
        "description": "Tra cứu tên khách, phòng theo từng chặng, ngày nhận/trả và trạng thái lưu trú. event=list để liệt kê; event=search để tra khách/phòng được nêu, backend giữ bộ chọn riêng. Không trả liên hệ, giấy tờ, ghi chú hoặc số tiền.",
        "metrics": ("stay_details",),
        "permission": "reservations.view",
        "required": ("event",),
        "handler": "read_stays",
        "events": ("list", "search"),
        "filters": ("all", "CONFIRMED", "IN_HOUSE", "CHECKED_OUT", "CANCELLED", "NO_SHOW"),
    },
}


def read_operational(tenant_id, task):
    """Use existing snapshots locally, return counts only, and recheck source rights."""
    from .models import utcnow

    definition = TOOL_REGISTRY[task["tool"]]

    @require_tenant(definition["permission"])
    def read(tenant_id):
        if task["tool"] == "rooms.status":
            from pms_api.catalog.application import catalog_snapshot

            rows = [
                row
                for row in catalog_snapshot(tenant_id).get("rooms", [])
                if row.get("active") is not False
            ]
            field, label = "condition", "phòng theo tình trạng hiện tại"
        elif task["tool"] == "housekeeping.tasks":
            from pms_api.housekeeping.application import housekeeping_snapshot

            rows = [
                row
                for row in housekeeping_snapshot(tenant_id).get("housekeepingTasks", [])
                if task["start"] <= row.get("date", "") < task["end"]
            ]
            field, label = "status", "nhiệm vụ buồng phòng"
        else:
            from pms_api.bookings.application import booking_snapshot

            rows = booking_snapshot(tenant_id).get("bookings", [])
            event = task["event"]
            rows = [
                row
                for row in rows
                if (
                    task["start"]
                    <= row.get("checkIn" if event == "arrival" else "checkOut", "")
                    < task["end"]
                    if event in {"arrival", "departure"}
                    else row.get("checkIn", "9999") < task["end"]
                    and row.get("checkOut", "0000") > task["start"]
                )
            ]
            field, label = (
                "status",
                {
                    "arrival": "booking có ngày nhận phòng trong kỳ",
                    "departure": "booking có ngày trả phòng trong kỳ",
                    "stay": "booking có khoảng lưu trú giao với kỳ",
                }[event],
            )
        selected = task.get("filter", "all")
        if selected != "all":
            rows = [row for row in rows if row.get(field) == selected]
        counts = {}
        for row in rows:
            status = row.get(field, "unknown")
            counts[status] = counts.get(status, 0) + 1
        return {
            "count": len(rows),
            "counts": counts,
            "label": label,
            "source": f"/api/tenants/{tenant_id}/workspace",
            "asOf": utcnow().isoformat(),
        }

    return read(tenant_id)


def tool_for(metric):
    return next((name for name, tool in TOOL_REGISTRY.items() if metric in tool["metrics"]), None)


def read_availability(tenant_id, plan):
    @require_tenant("rooms.view")
    def read(tenant_id):
        from pms_api.catalog.application import handle_availability

        query = urlencode({"start": plan["start"], "end": plan["end"]})
        path = f"/api/tenants/{tenant_id}/availability?{query}"
        with runtime().request_scope(path, method="GET"):
            result = handle_availability(tenant_id)
        # Only aggregate fields leave the service; no guest or booking identifiers.
        daily = {}
        for row in result["availability"]:
            day = row["date"]
            daily[day] = daily.get(day, 0) + int(row["available"])
        from .models import utcnow

        return {"days": daily, "source": path, "asOf": utcnow().isoformat()}

    return read(tenant_id)


def read_report(tenant_id, plan):
    # Reuse the permission and entitlement checks protecting the corresponding API.
    @require_tenant("reports.view")
    def read(tenant_id):
        from pms_api.reports.application import handle_financial_report, handle_operating_report

        query = urlencode(
            {
                "start_date": plan["start"],
                "end_date": plan["end"],
                "currency": plan["currency"],
                "basis": "original",
            }
        )
        operational = plan["metric"] in {"occupancy", "bookings", "operations"}
        path = f"/api/tenants/{tenant_id}/reports/{'operations' if operational else 'financial'}?{query}"
        with runtime().request_scope(path, method="GET"):
            report = (handle_operating_report if operational else handle_financial_report)(
                tenant_id
            )
        # An allowlist projection also protects callers if the report later adds PII.
        summary = {
            k: str(report["summary"][k])
            for k in (
                *MONEY_KEYS,
                "servedNights",
                "bookings",
                "reservedNights",
                "capacityNights",
                "reservedOccupancyPercent",
            )
            if k in report["summary"]
        }
        return {
            "values": summary,
            "source": path,
            "currency": report["currency"],
            "start": report["start"],
            "end": report["end"],
            "asOf": report.get("asOf"),
            "rows": len(report.get("rows", [])),
            "series": [
                {
                    key: str(row[key])
                    for key in (
                        "date",
                        *MONEY_KEYS,
                        "servedNights",
                        "reservedNights",
                        "capacityNights",
                    )
                    if key in row
                }
                for row in report.get("rows", [])
            ],
        }

    return read(tenant_id)


def authorize_replay(tenant_id, required_action):
    if isinstance(required_action, list):
        for action in required_action:
            authorize_replay(tenant_id, action)
        return
    if required_action:

        @require_tenant(required_action)
        def allowed(tenant_id):
            return True

        allowed(tenant_id)
