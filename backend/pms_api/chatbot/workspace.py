"""Project an already-authorized workspace into counts, without additional IO."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from pms_api.security import ROLE_ACTIONS

from .workspace_records import workspace_records


def workspace_context(snapshot, *, tenant_id, actor_id, role, now=None):
    now = now or datetime.now(UTC)
    settings = snapshot.get("settings", {})
    timezone = settings.get("timezone", "Asia/Ho_Chi_Minh")
    zone = ZoneInfo(timezone)
    day = now.astimezone(zone).date()
    # Counts and report prompts for "today" must not cross a hotel business date.
    midnight = datetime.combine(day + timedelta(days=1), datetime.min.time(), zone)
    expires_at = min(now + timedelta(minutes=5), midnight.astimezone(UTC))
    today, tomorrow = day.isoformat(), (day + timedelta(days=1)).isoformat()
    features = snapshot.get("features", {})

    def allowed(action, feature=None):
        return (feature is None or bool(features.get(feature))) and (
            role == "HOTEL_OWNER" or action in ROLE_ACTIONS.get(role, set())
        )

    rooms = [r for r in snapshot.get("rooms", []) if r.get("active") is not False]
    bookings = snapshot.get("bookings", [])
    metrics = {}
    room_access = allowed("rooms.view", "ROOM_DIAGRAM")
    booking_access = allowed("reservations.view", "RESERVATION_VIEW")
    if room_access:
        metrics["roomsTotal"] = len(rooms)
        metrics["roomsMaintenance"] = sum(r.get("condition") == "maintenance" for r in rooms)
    if allowed("housekeeping.view", "HOUSEKEEPING"):
        for condition, name in (
            ("dirty", "roomsDirty"),
            ("clean", "roomsClean"),
            ("inspection", "roomsInspection"),
        ):
            metrics[name] = sum(r.get("condition") == condition for r in rooms)
    if booking_access:
        metrics.update(
            bookingsInHouse=sum(b.get("status") == "IN_HOUSE" for b in bookings),
            arrivalsToday=sum(
                b.get("status") == "CONFIRMED" and b.get("checkIn") == today for b in bookings
            ),
            departuresToday=sum(
                b.get("status") == "IN_HOUSE" and b.get("checkOut") == today for b in bookings
            ),
        )
    if room_access and booking_access:
        # Same half-open night overlap used by the room availability UI. This is
        # bookable inventory for tonight, not the current physical room status.
        occupied = set()
        for booking in bookings:
            if booking.get("status") not in {"CONFIRMED", "IN_HOUSE"}:
                continue
            stays = booking.get("roomStays") or [
                {"room": room, "start": booking.get("checkIn"), "end": booking.get("checkOut")}
                for room in (booking.get("rooms") or [booking.get("room")])
                if room is not None
            ]
            for stay in stays:
                if (
                    stay.get("start")
                    and stay.get("end")
                    and stay["start"] < tomorrow
                    and stay["end"] > today
                ):
                    occupied.add(str(stay["room"]))
        blocked = snapshot.get("roomBlocks", [])
        bookable = [
            str(room["id"])
            for room in rooms
            if (
                str(room["id"]) not in occupied
                and room.get("condition") != "maintenance"
                and not any(
                    (
                        str(block.get("room")) == str(room["id"])
                        or (room.get("uuid") and block.get("roomId") == room["uuid"])
                    )
                    and block.get("start", "9999") < tomorrow
                    and block.get("end", "0000") > today
                    for block in blocked
                )
            )
        ]
        metrics["roomsBookableTonight"] = len(bookable)
    currency = settings.get("currency", "VND")
    sections = workspace_records(snapshot, allowed)
    if room_access and booking_access:
        for room in sections.get("rooms", []):
            room["bookableTonight"] = room["room"] in bookable
    return {
        "version": 1,
        "tenantId": tenant_id,
        "actorId": actor_id,
        "role": role,
        "asOf": now.isoformat(),
        "expiresAt": expires_at.isoformat(),
        "businessDate": today,
        "timezone": timezone,
        "source": f"/api/tenants/{tenant_id}/workspace",
        "metrics": metrics,
        "sections": sections,
        "accessVersion": hashlib.sha256(
            json.dumps({"role": role, "features": features}, sort_keys=True).encode()
        ).hexdigest(),
        "reportPeriod": {
            "start": (day - timedelta(days=7)).isoformat(),
            "end": today,
            "currency": currency,
        }
        if allowed("reports.view", "REPORTS_BASIC")
        and currency
        in {"VND", "USD", "EUR", "CNY", "GBP", "JPY", "KRW", "AUD", "CAD", "THB", "SGD"}
        else None,
    }
