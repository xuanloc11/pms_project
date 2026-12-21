"""Add fictional business scenarios to the managed localhost database only.

Preview by default; --apply inserts one atomic, repeatable dataset. No credentials,
existing records, provider settings, OTA connections or jobs are changed.
"""

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from pms_api import create_app  # noqa: E402
from pms_api.bookings.models import (  # noqa: E402
    BookingNote,
    Charge,
    Guest,
    LedgerEntry,
    Payment,
    Refund,
    Reservation,
    ReservationGuest,
    ReservationNight,
    ReservationRoom,
)
from pms_api.catalog.application import lock_inventory  # noqa: E402
from pms_api.catalog.models import (  # noqa: E402
    DailyRate,
    Master,
    PhysicalRoom,
    RoomBlock,
    RoomType,
)
from pms_api.core_models import Tenant, TenantUser  # noqa: E402
from pms_api.extensions import db  # noqa: E402
from pms_api.housekeeping.models import (  # noqa: E402
    HousekeepingLog,
    HousekeepingShift,
    HousekeepingStaff,
    HousekeepingTask,
)
from pms_api.inventory.application import add_movement  # noqa: E402
from pms_api.inventory.models import InventoryDocument, StockBalance  # noqa: E402
from pms_api.security import set_context  # noqa: E402
from pms_api.subscriptions import ensure_quota  # noqa: E402
from scripts.local_postgres import DATABASE, SetupError, connect, credentials  # noqa: E402

HOTELS = (("TNT1092", "local-owner", "a", 24), ("TNT1088", "local-owner-b", "b", 12))
ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
ZERO = Decimal(0)


def local_target(app):
    url = app.config["SQLALCHEMY_DATABASE_URI"]
    stored = credentials()
    if (
        app.config["APP_ENV"] != "development"
        or url.host not in {"127.0.0.1", "localhost"}
        or url.database != DATABASE
        or url.port != stored["port"]
    ):
        raise SetupError("Refusing a database outside the managed local development cluster.")
    with connect(stored, DATABASE):
        pass  # Authenticates and checks the actual PostgreSQL data directory.


def at(day, hour=10):
    return datetime.combine(day, time(hour), ZONE).astimezone(UTC)


def money(amount):
    return {"base_currency": "VND", "exchange_rate": Decimal(1), "base_amount": amount}


def scenarios(today, room_count, *, secondary=False):
    """Fictional, deterministic stays, including non-overlapping historical nights."""
    previous = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    occupied, rows = set(), []

    def add(start, end, status, room, *, paid="full", refund=False):
        days = [start + timedelta(days=i) for i in range((end - start).days)]
        if status not in {"CANCELLED", "NO_SHOW"}:
            if any((room, day) in occupied for day in days):
                return False
            occupied.update((room, day) for day in days)
        rows.append(dict(start=start, end=end, status=status, room=room, paid=paid, refund=refund))
        return True

    day, serial = previous, 0
    while day < today:
        for slot in range(1 if secondary else 2 + int(day.weekday() >= 4)):
            end = min(day + timedelta(days=1 + (serial % 3)), today)
            for attempt in range(room_count - 6):
                room = (serial + slot + attempt) % (room_count - 6)
                if add(day, end, "CHECKED_OUT", room):
                    break
            serial += 1
        if (day - previous).days % 8 == 0:
            add(day, day + timedelta(days=2), "CANCELLED", 0, paid="partial", refund=True)
            add(day, day + timedelta(days=1), "NO_SHOW", 1, paid="none")
        day += timedelta(days=1)
    base = room_count - 6
    for start, end, status, room, paid in (
        (-2, 2, "IN_HOUSE", base, "partial"),
        (-1, 1, "IN_HOUSE", base + 1, "none"),
        (-3, 0, "IN_HOUSE", base + 2, "partial"),
        (0, 2, "CONFIRMED", base + 3, "partial"),
        (1, 3, "CONFIRMED", base + 4, "none"),
        (1, 2, "CONFIRMED", base + 5, "partial"),
    ):
        if not add(
            today + timedelta(days=start), today + timedelta(days=end), status, room, paid=paid
        ):
            raise ValueError("Demo scenario overlaps another stay.")
    for offset in range(4):
        add(
            today + timedelta(days=6 + offset),
            today + timedelta(days=8 + offset),
            "CONFIRMED",
            offset,
        )
    add(
        today + timedelta(days=2),
        today + timedelta(days=4),
        "CANCELLED",
        0,
        paid="partial",
        refund=True,
    )
    return rows


def seed_hotel(tenant_id, actor, suffix, room_count, today):
    set_context(actor, tenant_id)
    tenant = db.session.get(Tenant, tenant_id)
    member = db.session.scalar(
        select(TenantUser).where(
            TenantUser.tenant_id == tenant_id,
            TenantUser.user_id == actor,
            TenantUser.role == "HOTEL_OWNER",
            TenantUser.active.is_(True),
        )
    )
    if not tenant or not member or tenant.status != "active":
        raise SetupError(
            "Expected active local demo hotel/owner is missing; no records were changed."
        )
    prefix = f"demo-ai-v1-{suffix}-"

    def key(value):
        return prefix + str(value)

    marker = db.session.get(Master, key("dataset"))
    if marker:
        return {"tenant": tenant_id, "skipped": True, **marker.data}
    ensure_quota(tenant_id, "rooms", room_count)
    created = Counter()

    def add(model, label, **values):
        row = model(id=key(label), tenant_id=tenant_id, **values)
        db.session.add(row)
        created[model.__tablename__] += 1
        return row

    def master(label, catalog, name, **data):
        return add(Master, label, catalog=catalog, name="DEMO · " + name, data=data)

    types = [
        add(
            RoomType,
            f"type-{i}",
            name="DEMO · " + name,
            code=f"DEMO-{i}",
            base_price=Decimal(price),
            capacity=capacity,
            floor=str(i + 2),
        )
        for i, (name, price, capacity) in enumerate(
            (("Superior", "750000", 2), ("Deluxe", "1100000", 2), ("Family Suite", "1650000", 4))
        )
    ]
    db.session.flush()
    rooms = []
    for i in range(room_count):
        condition = ("clean", "clean", "inspection", "dirty", "dirty", "clean")[i % 6]
        if i in {room_count - 8, room_count - 7}:
            condition = "maintenance"
        rooms.append(
            add(
                PhysicalRoom,
                f"room-{i}",
                room_type_id=types[i % 3].id,
                number=f"D{201 + i}",
                floor=str(2 + i // 8),
                area="DEMO",
                condition=condition,
                housekeeping_revision=1,
            )
        )
    sources = [
        master(f"source-{i}", "bookingSources", name, type=kind)
        for i, (name, kind) in enumerate(
            (("Khách trực tiếp", "direct"), ("OTA mô phỏng", "ota"), ("Công ty lữ hành", "agency"))
        )
    ]
    services = [
        master(f"service-{i}", "services", name, price=price, unit=unit, category="DEMO")
        for i, (name, price, unit) in enumerate(
            (
                ("Ăn sáng buffet", "95000", "Lần"),
                ("Giặt ủi", "120000", "Lần"),
                ("Đưa đón sân bay", "350000", "Lần"),
                ("Nước suối", "15000", "Chai"),
                ("Trả phòng muộn", "250000", "Lần"),
            )
        )
    ]
    methods = [
        master(f"method-{i}", "paymentMethods", name, type=kind)
        for i, (name, kind) in enumerate((("Tiền mặt", "cash"), ("Chuyển khoản", "bank")))
    ]
    funds = [
        master(f"fund-{i}", "funds", name, type=kind, currency="VND")
        for i, (name, kind) in enumerate((("Quỹ tiền mặt", "cash"), ("Quỹ ngân hàng", "bank")))
    ]
    db.session.flush()
    first = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    for offset in range((today - first).days + 15):
        day = first + timedelta(days=offset)
        for i, room_type in enumerate(types):
            price = room_type.base_price * (Decimal("1.15") if day.weekday() >= 4 else Decimal(1))
            add(
                DailyRate,
                f"rate-{offset}-{i}",
                room_type_id=room_type.id,
                date=day,
                price=price,
                stop_sell=False,
            )
    for i in (room_count - 8, room_count - 7):
        add(
            RoomBlock,
            f"block-{i}",
            room_id=rooms[i].id,
            start_date=today,
            end_date=today + timedelta(days=5),
            reason="DEMO: bảo trì điều hòa / kiểm tra đường nước",
        )
    db.session.flush()

    plans = scenarios(today, room_count, secondary=suffix == "b")
    for i, plan in enumerate(plans):
        room, start, end = rooms[plan["room"]], plan["start"], plan["end"]
        room_type = types[plan["room"] % 3]
        prices = [
            room_type.base_price
            * (Decimal("1.15") if (start + timedelta(days=j)).weekday() >= 4 else Decimal(1))
            for j in range((end - start).days)
        ]
        total = sum(prices, ZERO)
        status = plan["status"]
        source = sources[i % len(sources)]
        guest = add(
            Guest,
            f"guest-{i}",
            name=f"Khách DEMO {suffix.upper()}{i + 1:03d}",
            email=f"guest-{suffix}-{i + 1}@example.invalid",
            nationality="VN",
        )
        booking = add(
            Reservation,
            f"booking-{i}",
            status=status,
            check_in=start,
            check_out=end,
            source_id=source.id,
            source_name=source.name,
            currency="VND",
            **money(total),
            pricing_snapshot={"localDemo": True, "roomTotal": str(total)},
            guest_name=guest.name,
            created_at=at(start - timedelta(days=5)),
            checked_in_at=at(start, 14) if status in {"IN_HOUSE", "CHECKED_OUT"} else None,
            checked_out_at=at(end, 11) if status == "CHECKED_OUT" else None,
            cancelled_at=at(min(start, today)) if status == "CANCELLED" else None,
            no_show_at=at(start, 23) if status == "NO_SHOW" else None,
        )
        db.session.flush()
        add(
            ReservationGuest,
            f"guest-link-{i}",
            reservation_id=booking.id,
            guest_id=guest.id,
            is_primary=True,
        )
        add(
            ReservationRoom,
            f"stay-{i}",
            reservation_id=booking.id,
            room_id=room.id,
            room_number=room.number,
            room_type_id=room_type.id,
            check_in=start,
            check_out=end,
            active=status in {"CONFIRMED", "IN_HOUSE"},
        )
        for j, price in enumerate(prices):
            add(
                ReservationNight,
                f"night-{i}-{j}",
                reservation_id=booking.id,
                room_id=room.id,
                room_number=room.number,
                room_type_id=room_type.id,
                date=start + timedelta(days=j),
                price=price,
                **money(price),
            )
        if status in {"IN_HOUSE", "CHECKED_OUT"} and i % 3 == 0:
            service = services[i % 2]
            amount = Decimal(service.data["price"]) * 2
            add(
                Charge,
                f"charge-{i}",
                reservation_id=booking.id,
                service_id=service.id,
                description=service.name,
                kind="service",
                quantity=2,
                unit_price=Decimal(service.data["price"]),
                amount=amount,
                currency="VND",
                user_id=actor,
                created_at=at(start, 17),
                **money(amount),
            )
            total += amount
        add(
            BookingNote,
            f"note-{i}",
            reservation_id=booking.id,
            user_id=actor,
            text="DEMO — "
            + (
                "Khách đến muộn; còn dư nợ cần thu trước khi trả phòng."
                if plan["paid"] != "full"
                else "Đặt phòng giả để kiểm thử báo cáo."
            ),
            created_at=at(start - timedelta(days=4)),
        )
        if plan["paid"] != "none":
            amount = total if plan["paid"] == "full" else (total / 2).quantize(Decimal("1"))
            paid_day = end if status == "CHECKED_OUT" else min(start, today)
            method, fund = methods[i % 2], funds[i % 2]
            payment = add(
                Payment,
                f"payment-{i}",
                reservation_id=booking.id,
                method_id=method.id,
                fund_id=fund.id,
                method_name=method.name,
                fund_name=fund.name,
                amount=amount,
                currency="VND",
                note="DEMO: thanh toán giả",
                user_id=actor,
                created_at=at(paid_day),
                **money(amount),
            )
            db.session.flush()
            add(
                LedgerEntry,
                f"receipt-{i}",
                reservation_id=booking.id,
                payment_id=payment.id,
                fund_id=fund.id,
                kind="payment",
                amount=amount,
                currency="VND",
                user_id=actor,
                description="DEMO: tiền thu từ booking",
                created_at=at(paid_day),
                booked_at=paid_day,
                **money(amount),
            )
            if plan["refund"]:
                refund = add(
                    Refund,
                    f"refund-{i}",
                    reservation_id=booking.id,
                    payment_id=payment.id,
                    amount=amount,
                    currency="VND",
                    reason="DEMO: hủy và hoàn cọc toàn bộ",
                    user_id=actor,
                    created_at=at(paid_day, 11),
                    **money(amount),
                )
                db.session.flush()
                add(
                    LedgerEntry,
                    f"refund-ledger-{i}",
                    reservation_id=booking.id,
                    refund_id=refund.id,
                    fund_id=fund.id,
                    kind="refund",
                    amount=-amount,
                    currency="VND",
                    user_id=actor,
                    description="DEMO: hoàn tiền giả",
                    created_at=at(paid_day, 11),
                    booked_at=paid_day,
                    **money(-amount),
                )
    db.session.flush()
    inventory = lock_inventory(
        tenant_id, [row.id for row in types], first, today + timedelta(days=15)
    )
    for (type_id, day), row in inventory.items():
        row.booked_rooms = db.session.scalar(
            select(func.count())
            .select_from(ReservationRoom)
            .where(
                ReservationRoom.tenant_id == tenant_id,
                ReservationRoom.room_type_id == type_id,
                ReservationRoom.active.is_(True),
                ReservationRoom.check_in <= day,
                ReservationRoom.check_out > day,
            )
        )
    db.session.flush()

    staff = [add(HousekeepingStaff, f"staff-{i}", name=f"Nhân viên DEMO {i + 1}") for i in range(4)]
    db.session.flush()
    for offset in range(-2, 3):
        day = today + timedelta(days=offset)
        shifts = [
            add(
                HousekeepingShift,
                f"shift-{offset}-{i}",
                staff_id=person.id,
                date=day,
                start_time=time(8),
                end_time=time(17),
                note="Ca DEMO",
            )
            for i, person in enumerate(staff)
        ]
        db.session.flush()
        for i, room in enumerate(rooms):
            if room.condition == "maintenance":
                continue
            status = (
                "pending"
                if offset > 0
                else ("completed", "completed", "pending", "cancelled")[i % 4]
                if offset < 0
                else ("completed", "pending", "inspection", "in_progress", "pending", "cancelled")[
                    i % 6
                ]
            )
            assigned = status != "pending" or i % 2 == 0
            task = add(
                HousekeepingTask,
                f"task-{offset}-{i}",
                room_id=room.id,
                staff_id=staff[i % 4].id if assigned else None,
                shift_id=shifts[i % 4].id if assigned else None,
                date=day,
                kind=("dirty", "arrival", "stayover", "checkout")[i % 4],
                source_key=key(f"task-{offset}-{i}"),
                status=status,
                note="DEMO: kiểm tra minibar, khăn và vệ sinh phòng",
                room_revision=1,
                created_at=at(min(day, today), 8),
                started_at=at(day, 9)
                if status in {"in_progress", "inspection", "completed"}
                else None,
                completed_at=at(day, 10) if status == "completed" else None,
            )
            db.session.flush()
            add(
                HousekeepingLog,
                f"hk-log-{offset}-{i}",
                task_id=task.id,
                room_id=room.id,
                user_id=actor,
                event="demo.seed",
                details={"synthetic": True, "status": status},
                created_at=at(min(day, today), 8),
            )

    warehouse = master("warehouse", "warehouses", "Kho buồng phòng")
    items = [
        master(
            f"item-{i}",
            "items",
            name,
            sku=f"DEMO-{suffix.upper()}-{i}",
            unit=unit,
            minStock=minimum,
        )
        for i, (name, unit, minimum) in enumerate(
            (
                ("Khăn tắm", "Cái", 20),
                ("Dầu gội", "Chai", 15),
                ("Nước suối kho", "Chai", 24),
                ("Bộ bàn chải", "Bộ", 10),
                ("Giấy vệ sinh", "Gói", 20),
            )
        )
    ]
    db.session.flush()
    document = add(
        InventoryDocument,
        "stock-receipt",
        kind="receipt",
        date=today - timedelta(days=7),
        warehouse_id=warehouse.id,
        warehouse_name=warehouse.name,
        currency="VND",
        note="DEMO: nhập kho giả; có mặt hàng hết hoặc dưới tồn tối thiểu",
        user_id=actor,
        input_lines=[
            {"itemId": item.id, "quantity": str(quantity), "unitCost": "15000"}
            for item, quantity in zip(items, (8, 0, 96, 4, 40))
            if quantity
        ],
    )
    db.session.flush()
    for i, (item, quantity) in enumerate(zip(items, (8, 0, 96, 4, 40))):
        balance = add(
            StockBalance,
            f"stock-{i}",
            warehouse_id=warehouse.id,
            item_id=item.id,
            quantity=ZERO,
            cost_value=ZERO,
        )
        db.session.flush()
        if quantity:
            movement = add_movement(
                document, balance, warehouse, item, Decimal(quantity), Decimal(quantity * 15000)
            )
            movement.created_at = at(today - timedelta(days=7))
            created["stock_movements"] += 1
    db.session.flush()
    summary = {
        "version": 1,
        "anchorDate": today.isoformat(),
        "added": dict(created),
        "statuses": dict(Counter(plan["status"] for plan in plans)),
        "historyStart": first.isoformat(),
        "futureEnd": (today + timedelta(days=15)).isoformat(),
    }
    add(Master, "dataset", catalog="demoDatasets", name="DEMO AI v1", data=summary)
    db.session.flush()
    return {"tenant": tenant_id, "skipped": False, **summary}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Commit the fictional local dataset.")
    args = parser.parse_args()
    app = create_app()
    try:
        local_target(app)
        with app.app_context():
            today = datetime.now(ZONE).date()
            results = [seed_hotel(*hotel, today) for hotel in HOTELS]
            if args.apply:
                db.session.commit()
            else:
                db.session.rollback()
            print(
                json.dumps(
                    {
                        "mode": "committed" if args.apply else "preview_rolled_back",
                        "database": DATABASE,
                        "hotels": results,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
    except (SetupError, SQLAlchemyError) as error:
        # Never print connection strings, parameters or credentials from DB errors.
        raise SystemExit(
            f"Local demo seed stopped and rolled back: {type(error).__name__}"
        ) from None


if __name__ == "__main__":
    main()
