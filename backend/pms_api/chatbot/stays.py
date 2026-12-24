"""Private, read-only guest/stay lookup. Records and selectors stay on the host."""

import re
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select

from ..extensions import db
from ..security import require_tenant
from .domain import normalized
from .models import utcnow

MAX_ROWS = 20


@require_tenant("reservations.view")
def read_entities(tenant_id):
    from ..bookings.models import Guest, Reservation, ReservationGuest, ReservationRoom

    # Only names linked to this hotel's reservations; no phone, email or ID papers.
    primary = db.session.scalars(
        select(Reservation.guest_name).where(Reservation.tenant_id == tenant_id).distinct()
    )
    companions = db.session.scalars(
        select(Guest.name)
        .join(
            ReservationGuest,
            (ReservationGuest.tenant_id == Guest.tenant_id)
            & (ReservationGuest.guest_id == Guest.id),
        )
        .where(Guest.tenant_id == tenant_id, ReservationGuest.tenant_id == tenant_id)
        .distinct()
    )
    rooms = db.session.scalars(
        select(ReservationRoom.room_number).where(ReservationRoom.tenant_id == tenant_id).distinct()
    )
    return {"guests": sorted(set(primary) | set(companions)), "rooms": sorted(set(rooms))}


def _fold(text):
    parts, positions = [], []
    for index, character in enumerate(text):
        value = normalized(character)
        parts.extend(value)
        positions.extend([index] * len(value))
    return "".join(parts), positions


def mask_and_select(text, entities):
    folded, positions = _fold(text)
    spans, selection = [], {}
    for domain, marker in (("guests", "guest"), ("rooms", "room")):
        found = []
        for value in entities.get(domain, []):
            if not value:
                continue
            pattern = r"(?<!\w)" + re.escape(normalized(str(value))) + r"(?!\w)"
            for match in re.finditer(pattern, folded):
                # A bare number can be a year/count. Room selectors need an explicit label.
                if (
                    marker == "room"
                    and folded.strip(" .!?") != normalized(str(value))
                    and not re.search(
                        r"(?:phong|room|房间|房)\s*[:#-]?\s*$", folded[: match.start()]
                    )
                ):
                    continue
                spans.append(
                    (positions[match.start()], positions[match.end() - 1] + 1, marker, str(value))
                )
                found.append(str(value))
        if found:
            selection[marker] = sorted(set(found))
    # Longest name wins overlapping matches; replacements do not change the host selector.
    accepted = []
    for span in sorted(spans, key=lambda item: item[1] - item[0], reverse=True):
        if not any(span[0] < old[1] and span[1] > old[0] for old in accepted):
            accepted.append(span)
    selection = {}
    end, masked = len(text), []
    for start, stop, marker, value in sorted(accepted, reverse=True):
        if stop <= end:
            masked.extend([text[stop:end], f"[{marker}]"])
            selection.setdefault(marker, []).append(value)
            end = start
    selection = {key: sorted(set(values)) for key, values in selection.items()}
    masked.append(text[:end])
    return "".join(reversed(masked)), selection


def prepare(data, entities):
    from .planner import redact

    messages, selection = [], {}
    for index, message in enumerate(data["messages"]):
        if message["role"] != "user":
            continue
        masked, found = mask_and_select(message["content"], entities)
        messages.append({"role": "user", "content": masked})
        if index == len(data["messages"]) - 1:
            selection = found
    current = data["messages"][-1]["content"]
    explicit = (
        bool(selection)
        or "[person]" in redact(current)
        or bool(
            re.search(
                r"(?:phong|room|房间)\s*[:#-]?\s*[a-z]*\d+|^(?:[a-z]+\d+)$|khach ten|guest named|[\"“][^\"”]+[\"”]",
                normalized(current).strip(),
            )
        )
    )
    return {"messages": messages, "selection": selection, "requested": explicit}


def bind_plan(plan, document, selectors, locale):
    """Called only AFTER completion: bind a local selector to a validated stay plan."""
    from .presentation import presentation, tx

    tasks = plan.get("tasks") or plan.get("conversationState", {}).get("tasks", [])
    details = [task for task in tasks if task["tool"] == "reservations.details"]
    if not details:
        if selectors.get("current") and plan.get("intent") not in {
            "deny",
            "documentation",
            "unsupported",
        }:
            with presentation(locale):
                return {
                    "intent": "unsupported",
                    "content": tx(
                        "Tra cứu theo khách hoặc phòng hiện hỗ trợ thông tin lưu trú. Vui lòng chọn câu hỏi về khách, phòng và ngày nhận/trả."
                    ),
                    "conversationState": {},
                }
        return plan
    selected = selectors.get("current") or (
        selectors.get("previous")
        if document["contextMode"] == "continue"
        and not selectors.get("currentRequested")
        and any(task["event"] == "search" for task in details)
        else None
    )
    if selectors.get("currentRequested"):
        for task in details:
            task["event"] = "search"
    if selected:
        for task in details:
            task["event"] = "search"
        plan["privateSelection"] = selected
        plan.setdefault("conversationState", {})["privateSelection"] = selected
        for task in plan["conversationState"].get("tasks", []):
            if task["tool"] == "reservations.details":
                task["event"] = "search"
    if any(task["event"] == "search" for task in details) and not selected:
        state = plan.get("conversationState", {})
        state["pending"] = list(dict.fromkeys([*state.get("pending", []), "guestOrRoom"]))
        with presentation(locale):
            return {
                "intent": "clarify",
                "missingParameters": state["pending"],
                "content": tx("Bạn cho biết tên đầy đủ của khách hoặc số phòng cần tra cứu?"),
                "suggestedQuestions": [],
                "conversationState": state,
            }
    return plan


def answer(tenant_id, task, selection=None):
    from common import ApiError

    from .presentation import number, tx

    result = lookup(tenant_id, task, selection)
    if (
        result["tenantId"] != tenant_id
        or result["source"] != f"/api/tenants/{tenant_id}/reservations"
    ):
        raise ApiError(503, "chatbot_source_unverified", "Chưa thể kiểm chứng nguồn lưu trú.")
    lines = [tx("Thông tin lưu trú theo đặt phòng:")]
    for row in result["rows"]:
        names = ", ".join(
            str(name).replace("\n", " ").replace("\r", " ")[:160] for name in row["guestNames"]
        )
        lines.append(
            tx(
                "Khách: {names}. Nhận phòng: {start}; trả phòng: {end}. Trạng thái: {status}.",
                names=names,
                start=row["checkIn"],
                end=row["checkOut"],
                status=tx(row["status"]),
            )
        )
        if not row["roomStays"]:
            lines.append(tx("Chưa có phòng được phân cho đặt phòng này."))
        for stay in row["roomStays"]:
            lines.append(
                tx(
                    "Phòng {room}: từ {start} đến {end} (không gồm ngày trả phòng).",
                    room=str(stay["room"])[:40],
                    start=stay["start"],
                    end=stay["end"],
                )
            )
    if not result["rows"]:
        lines.append(
            tx(
                "Không có đặt phòng phù hợp với điều kiện tra cứu. Bạn có thể kiểm tra lại tên khách, phòng hoặc khoảng thời gian."
            )
        )
    if result["truncated"]:
        lines.append(
            tx(
                "Đang hiển thị {shown}/{total} đặt phòng. Hãy bổ sung tên khách, số phòng hoặc kỳ để thu hẹp kết quả.",
                shown=number(len(result["rows"])),
                total=number(result["total"]),
            )
        )
    return {
        "content": "\n".join(lines),
        "privateData": True,
        "sources": [
            {
                "source": result["source"],
                "asOf": result["asOf"],
                "start": task["start"],
                "end": task["end"],
            }
        ],
        "requiredAction": "reservations.view",
        "toolCalls": ["reservations.details"],
        "verification": {
            "status": "verified",
            "checks": [
                "authorized_reservations",
                "tenant_scoped",
                "host_only_selector",
                "dated_room_assignments",
            ],
        },
    }


@require_tenant("reservations.view")
def read_records(tenant_id, task):
    from ..bookings.models import (
        Guest,
        Reservation,
        ReservationGuest,
        ReservationNight,
        ReservationRoom,
    )

    query = select(
        Reservation.id,
        Reservation.guest_name,
        Reservation.status,
        Reservation.check_in,
        Reservation.check_out,
    ).where(Reservation.tenant_id == tenant_id)
    if task["filter"] != "all":
        query = query.where(Reservation.status == task["filter"])
    if task["start"] and task["end"]:
        query = query.where(
            Reservation.check_in < date.fromisoformat(task["end"]),
            Reservation.check_out > date.fromisoformat(task["start"]),
        )
    bookings = db.session.execute(query.order_by(Reservation.check_in, Reservation.id)).all()
    ids = [row.id for row in bookings]
    guests, nights, allocations = defaultdict(list), defaultdict(list), defaultdict(list)
    if ids:
        for booking_id, name in db.session.execute(
            select(ReservationGuest.reservation_id, Guest.name)
            .join(
                Guest,
                (Guest.tenant_id == ReservationGuest.tenant_id)
                & (Guest.id == ReservationGuest.guest_id),
            )
            .where(
                ReservationGuest.tenant_id == tenant_id,
                Guest.tenant_id == tenant_id,
                ReservationGuest.reservation_id.in_(ids),
            )
        ):
            guests[booking_id].append(name)
        for booking_id, room, day in db.session.execute(
            select(
                ReservationNight.reservation_id, ReservationNight.room_number, ReservationNight.date
            )
            .where(
                ReservationNight.tenant_id == tenant_id, ReservationNight.reservation_id.in_(ids)
            )
            .order_by(ReservationNight.room_number, ReservationNight.date)
        ):
            rows = nights[booking_id]
            if rows and rows[-1]["room"] == room and rows[-1]["end"] == day.isoformat():
                rows[-1]["end"] = (day + timedelta(days=1)).isoformat()
            else:
                rows.append(
                    {
                        "room": room,
                        "start": day.isoformat(),
                        "end": (day + timedelta(days=1)).isoformat(),
                    }
                )
        for booking_id, room, start, end in db.session.execute(
            select(
                ReservationRoom.reservation_id,
                ReservationRoom.room_number,
                ReservationRoom.check_in,
                ReservationRoom.check_out,
            ).where(ReservationRoom.tenant_id == tenant_id, ReservationRoom.reservation_id.in_(ids))
        ):
            allocations[booking_id].append(
                {"room": room, "start": start.isoformat(), "end": end.isoformat()}
            )
    return [
        {
            "guestNames": sorted(set([row.guest_name, *guests[row.id]])),
            "status": row.status,
            "checkIn": row.check_in.isoformat(),
            "checkOut": row.check_out.isoformat(),
            "roomStays": nights[row.id] or allocations[row.id],
        }
        for row in bookings
    ]


def lookup(tenant_id, task, selection=None):
    # This guard is deliberately before any data access, even with injected readers in tests.
    @require_tenant("reservations.view")
    def read(tenant_id):
        rows = read_records(tenant_id, task)
        if task["event"] == "search":
            if (
                not selection
                or not set(selection) <= {"guest", "room"}
                or any(
                    not isinstance(values, list)
                    or not values
                    or any(not isinstance(value, str) or not value for value in values)
                    for values in selection.values()
                )
            ):
                raise ValueError("missing_private_selector")
            names = {normalized(value) for value in selection.get("guest", [])}
            rooms = set(selection.get("room", []))
            rows = [
                row
                for row in rows
                if (not names or names.intersection(normalized(name) for name in row["guestNames"]))
                and (
                    not rooms
                    or any(
                        stay["room"] in rooms
                        for stay in row["roomStays"]
                        if not task["start"]
                        or stay["start"] < task["end"]
                        and stay["end"] > task["start"]
                    )
                )
            ]
        return {
            "rows": rows[:MAX_ROWS],
            "total": len(rows),
            "limit": MAX_ROWS,
            "truncated": len(rows) > MAX_ROWS,
            "asOf": utcnow().isoformat(),
            "source": f"/api/tenants/{tenant_id}/reservations",
            "tenantId": tenant_id,
        }

    return read(tenant_id)
