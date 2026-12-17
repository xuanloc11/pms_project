"""Read-only offers for the opted-in public Dốc Mận page."""

import base64
import hashlib
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import monotonic

from flask import abort, g, jsonify, request
from sqlalchemy import select

from common import ApiError

from ..extensions import db
from .rendering import html_response

PAGE = ("de069ee2-f56f-4414-8894-b0a34fc50ede", "hotel-4462e90a-085", "doc-man-da-lat")
_lock = Lock()
_hits = {}


def enabled(publication):
    return (publication.tenant_id, publication.site_slug, publication.page_slug) == PAGE


@lru_cache(maxsize=1)
def widget():
    root = Path(__file__).parent
    script = (root / "static/concierge.js").read_text(encoding="utf-8")
    panel = (root / "templates/concierge.html").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return panel + "<script>" + script + "</script>", digest


def with_chat(publication):
    panel, digest = widget()
    html = publication.html.replace("</body>", panel + "</body>", 1)
    response = html_response(html)
    response.headers["Content-Security-Policy"] += (
        f"; script-src 'sha256-{digest}'; connect-src 'self'"
    )
    response.set_etag(hashlib.sha256((publication.etag + panel).encode()).hexdigest())
    return response


def allow_lookup(ip):
    # Per-worker ceiling also bounds memory when many source addresses rotate.
    with _lock:
        window = int(monotonic() // 60)
        if _hits.get("window") != window:
            _hits.clear()
            _hits.update(window=window, total=0)
        if _hits["total"] >= 120 or _hits.get(ip, 0) >= 30:
            return False
        _hits["total"] += 1
        _hits[ip] = _hits.get(ip, 0) + 1
        return True


def offers(tid, start, end):
    from ..bookings.models import ReservationRoom
    from ..catalog.application import quote_stay
    from ..catalog.models import PhysicalRoom, RoomBlock, RoomType, RoomTypeAvailability

    occupied = select(ReservationRoom.room_id).where(
        ReservationRoom.tenant_id == tid,
        ReservationRoom.active.is_(True),
        ReservationRoom.check_in < end,
        ReservationRoom.check_out > start,
    )
    blocked = select(RoomBlock.room_id).where(
        RoomBlock.tenant_id == tid, RoomBlock.start_date < end, RoomBlock.end_date > start
    )
    full = select(RoomTypeAvailability.room_type_id).where(
        RoomTypeAvailability.tenant_id == tid,
        RoomTypeAvailability.date >= start,
        RoomTypeAvailability.date < end,
        RoomTypeAvailability.booked_rooms >= RoomTypeAvailability.total_rooms,
    )
    candidates = (
        select(RoomType, PhysicalRoom.number)
        .join(PhysicalRoom, PhysicalRoom.room_type_id == RoomType.id)
        .where(
            RoomType.tenant_id == tid,
            RoomType.active.is_(True),
            RoomType.id.not_in(full),
            PhysicalRoom.tenant_id == tid,
            PhysicalRoom.active.is_(True),
            PhysicalRoom.condition != "maintenance",
            PhysicalRoom.id.not_in(occupied),
            PhysicalRoom.id.not_in(blocked),
        )
        .order_by(RoomType.base_price, PhysicalRoom.number)
    )
    seen = set()
    result = []
    for kind, number in db.session.execute(candidates):
        if kind.id in seen:
            continue
        seen.add(kind.id)
        try:
            quote = quote_stay(tid, [number], start.isoformat(), end.isoformat())
        except ApiError as exc:
            if exc.code in {"STOP_SELL", "ROOM_UNAVAILABLE", "ROOM_BLOCKED"}:
                continue
            raise
        result.append(
            dict(
                name=kind.name,
                capacity=kind.capacity,
                total=int(Decimal(quote["total"])),
                discount=int(Decimal(quote["pricingSnapshot"]["discountAmount"])),
            )
        )
    return sorted(result, key=lambda item: item["total"])


def lookup(tenant):
    from ..pricing.engine import business_date

    if not allow_lookup(request.remote_addr):
        abort(429)
    try:
        start, end = (
            date.fromisoformat(request.args.get(key, "")) for key in ("arrival", "departure")
        )
    except ValueError:
        abort(400)
    if not 0 <= (start - business_date(tenant)).days <= 365 or not 1 <= (end - start).days <= 30:
        abort(400)
    g.tenant = tenant
    response = jsonify(offers=offers(tenant.id, start, end))
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    return response
