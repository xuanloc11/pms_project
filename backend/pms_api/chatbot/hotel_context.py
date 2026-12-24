"""Bounded, permission-checked hotel JSON for semantic context, not final answers.

Read aggregate columns only. No guest/staff identity, notes, credentials, money,
hotel IDs or reservation IDs are exported to the model.
"""

import json
import re
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

from ..extensions import db
from ..security import require_tenant
from .planner import clock_context

VERSION = 1
MAX_GROUPS = 32
MAX_BYTES = 12000
STATUSES = ("CONFIRMED", "IN_HOUSE", "CHECKED_OUT", "CANCELLED", "NO_SHOW")
CONDITIONS = ("clean", "dirty", "inspection", "maintenance")
TASK_STATUSES = ("pending", "in_progress", "inspection", "completed", "cancelled")


def _daily(model, tenant_id, day_column, start, end, statuses):
    rows = db.session.execute(
        select(day_column, model.status, func.count())
        .where(
            model.tenant_id == tenant_id,
            day_column >= start,
            day_column < end,
            model.status.in_(statuses),
        )
        .group_by(day_column, model.status)
        .order_by(day_column, model.status)
        .limit(MAX_GROUPS + 1)
    ).all()
    return {
        "rows": [
            {"date": day.isoformat(), "status": status, "count": count}
            for day, status, count in rows[:MAX_GROUPS]
        ],
        "truncated": len(rows) > MAX_GROUPS,
    }


@require_tenant("rooms.view")
def read_rooms(tenant_id, today, start, end):
    from ..catalog.models import PhysicalRoom

    counts = dict(
        db.session.execute(
            select(PhysicalRoom.condition, func.count())
            .where(
                PhysicalRoom.tenant_id == tenant_id,
                PhysicalRoom.active.is_(True),
                PhysicalRoom.condition.in_(CONDITIONS),
            )
            .group_by(PhysicalRoom.condition)
        ).all()
    )
    return {
        "scope": "current_active_room_conditions",
        "totalActive": sum(counts.values()),
        "counts": {status: counts.get(status, 0) for status in CONDITIONS},
        "availabilityMeaning": "Room condition is not daily bookable inventory.",
    }


@require_tenant("reservations.view")
def read_reservations(tenant_id, today, start, end):
    from ..bookings.models import Reservation

    scope = Reservation.tenant_id == tenant_id
    counts = dict(
        db.session.execute(
            select(Reservation.status, func.count())
            .where(scope, Reservation.status.in_(STATUSES))
            .group_by(Reservation.status)
        ).all()
    )
    arrivals, departures, overdue = db.session.execute(
        select(
            func.count().filter(
                (Reservation.status == "CONFIRMED") & (Reservation.check_in == today)
            ),
            func.count().filter(
                (Reservation.status == "IN_HOUSE") & (Reservation.check_out == today)
            ),
            func.count().filter(
                (Reservation.status == "IN_HOUSE") & (Reservation.check_out < today)
            ),
        )
        .select_from(Reservation)
        .where(scope)
    ).one()
    return {
        "scope": "booking_counts_not_guest_counts",
        "allAvailableByStatus": {status: counts.get(status, 0) for status in STATUSES},
        "expectedArrivalsToday": arrivals,
        "dueDeparturesToday": departures,
        "overdueDepartures": overdue,
        "checkInDates": _daily(Reservation, tenant_id, Reservation.check_in, start, end, STATUSES),
        "checkOutDates": _daily(
            Reservation, tenant_id, Reservation.check_out, start, end, STATUSES
        ),
    }


@require_tenant("housekeeping.view")
def read_housekeeping(tenant_id, today, start, end):
    from ..housekeeping.models import HousekeepingTask

    overdue = db.session.scalar(
        select(func.count())
        .select_from(HousekeepingTask)
        .where(
            HousekeepingTask.tenant_id == tenant_id,
            HousekeepingTask.date < today,
            HousekeepingTask.status.in_(("pending", "in_progress", "inspection")),
        )
    )
    return {
        "scope": "task_counts_not_staff_records",
        "overdueOpenTasks": overdue,
        "taskDates": _daily(
            HousekeepingTask, tenant_id, HousekeepingTask.date, start, end, TASK_STATUSES
        ),
    }


def build(tenant_id, settings, allowed_tools, *, now=None, readers=None):
    """Server-owned projection; allowed_tools is already filtered by role/features."""
    now = now or datetime.now(UTC)
    clock = clock_context(settings, now=now)
    today = date.fromisoformat(clock["businessDate"])
    start, end = today - timedelta(days=7), today + timedelta(days=8)
    profile = {**clock}
    for key in ("checkInTime", "checkOutTime"):
        if isinstance(value := settings.get(key), str) and re.fullmatch(
            r"(?:[01]\d|2[0-3]):[0-5]\d", value
        ):
            profile[key] = value
    context = {
        "version": VERSION,
        "scope": "current_authenticated_hotel",
        "profile": profile,
        "asOf": now.isoformat(),
        "coverage": {
            "start": start.isoformat(),
            "endExclusive": end.isoformat(),
            "maxGroupsPerSeries": MAX_GROUPS,
            "dateWindowAppliesTo": "daily_series",
        },
        "observations": {},
        "purpose": "planning_context_only_recheck_tools_for_answers",
    }
    readers = readers or {
        "rooms": read_rooms,
        "reservations": read_reservations,
        "housekeeping": read_housekeeping,
    }
    tool_domains = {
        "rooms": {"rooms.status", "rooms.availability"},
        "reservations": {"reservations.activity", "reservations.details"},
        "housekeeping": {"housekeeping.tasks"},
    }
    for domain, tools in tool_domains.items():
        if set(allowed_tools) & tools:
            context["observations"][domain] = readers[domain](tenant_id, today, start, end)
    context["coverage"]["includedDomains"] = list(context["observations"])
    context["coverage"]["missingDomains"] = [
        key for key in tool_domains if key not in context["observations"]
    ]
    # Projection fields are bounded enums/counts/dates. If a future extension exceeds
    # the budget, omit its observations explicitly rather than silently truncating JSON.
    if len(json.dumps(context, ensure_ascii=False).encode()) > MAX_BYTES:
        context["observations"] = {}
        context["coverage"].update(
            includedDomains=[], missingDomains=list(tool_domains), omitted="context_budget"
        )
    return context
