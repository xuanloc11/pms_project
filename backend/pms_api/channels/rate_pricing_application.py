"""PMS-owned daily prices for the mapped outbound rate plan, with atomic ARI intent."""

import hashlib
import hmac
import json
import re
from datetime import timedelta

from sqlalchemy import select

from pms_api.admin.channex_remote_application import query_values
from pms_api.catalog.application import money_value, parse_date
from pms_api.composition import channel_adapter
from pms_api.ports import runtime

from ..catalog.models import DailyPlanRate, DailyRate, RoomRatePlan, RoomType
from ..core_models import uid
from ..extensions import db
from ..pricing.engine import business_date
from ..security import ApiError, audit
from .client import ProviderError, remote_id
from .credentials import load_credentials
from .models import ChannelConnection, ChannelMapping
from .service import catalog_options


def invalid(message="Thông tin thiết lập giá theo ngày/tuần không hợp lệ."):
    raise ApiError(422, "invalid_rate_schedule", message)


def schedule_days(start, end):
    first, last = (parse_date(start), parse_date(end))
    today = business_date(runtime().state.tenant)
    if not today <= first < last <= today + timedelta(days=730):
        invalid("Chọn ngày trong 730 ngày tới; ngày kết thúc không nằm trong khoảng áp dụng.")
    return [first + timedelta(days=i) for i in range((last - first).days)]


def target(tenant_id, rate_plan_id, data):
    try:
        rate_plan_id = remote_id(rate_plan_id)
    except ProviderError:
        invalid("Rate Plan ID không hợp lệ.")
    connection = db.session.scalar(
        select(ChannelConnection).where(ChannelConnection.tenant_id == tenant_id)
    )
    if connection is None or (connection.environment, connection.property_id) != (
        data.get("environment"),
        data.get("propertyId"),
    ):
        raise ApiError(
            409, "channel_configuration_changed", "Kết nối đã thay đổi. Tải lại thiết lập gói giá."
        )
    mapping = db.session.scalar(
        select(ChannelMapping).where(
            ChannelMapping.tenant_id == tenant_id,
            ChannelMapping.remote_rate_plan_id == rate_plan_id,
            ChannelMapping.active.is_(True),
            ChannelMapping.pause_requested.is_(False),
        )
    )
    if mapping is None:
        raise ApiError(
            409,
            "channel_rate_source_required",
            "Ghép gói giá này làm nguồn gửi giá từ PMS trước khi thiết lập giá theo ngày/tuần.",
        )
    room = db.session.scalar(
        select(RoomType).where(
            RoomType.tenant_id == tenant_id,
            RoomType.id == mapping.room_type_id,
            RoomType.active.is_(True),
        )
    )
    if room is None:
        raise ApiError(409, "channel_room_type_inactive", "Loại phòng PMS đã tạm ngưng.")
    currency = (runtime().state.tenant.settings or {}).get("currency", "VND")
    try:
        client = channel_adapter(connection.environment, load_credentials(connection)["apiKey"])
        catalog = catalog_options(connection, client, currency, remote_view=True)
    except ProviderError as error:
        raise ApiError(
            503 if error.retryable else 422,
            error.code,
            "Chưa xác minh được gói giá Channex; kiểm tra kết nối và thử lại.",
        ) from None
    plan = next((row for row in catalog["ratePlans"] if row["id"] == rate_plan_id), None)
    if (
        not plan
        or not plan["editable"]
        or (not plan["supported"])
        or (plan["roomTypeId"] != mapping.remote_room_type_id)
    ):
        raise ApiError(
            409,
            "channel_rate_plan_unsupported",
            "Chỉ thiết lập lịch giá cho gói manual/per-room, một sức chứa chính và ghép đúng loại phòng.",
        )
    independent = db.session.scalar(
        select(RoomRatePlan).where(
            RoomRatePlan.tenant_id == tenant_id,
            RoomRatePlan.remote_rate_plan_id == rate_plan_id,
            RoomRatePlan.environment == connection.environment,
            RoomRatePlan.property_id == connection.property_id,
            RoomRatePlan.active.is_(True),
        )
    )
    return (connection, mapping, independent or room, plan, currency)


def schedule_json(connection, mapping, room, plan, currency, days):
    model = DailyPlanRate if isinstance(room, RoomRatePlan) else DailyRate
    target_column = model.rate_plan_id if isinstance(room, RoomRatePlan) else model.room_type_id
    overrides = {
        row.date: row
        for row in db.session.scalars(
            select(model).where(
                model.tenant_id == connection.tenant_id,
                target_column == room.id,
                model.date.in_(days),
            )
        )
    }
    result = {
        "environment": connection.environment,
        "propertyId": connection.property_id,
        "ratePlanId": plan["id"],
        "ratePlanName": plan["name"],
        "roomTypeId": mapping.room_type_id,
        "roomTypeName": room.name,
        "currency": currency,
        "timezone": (runtime().state.tenant.settings or {}).get("timezone", "Asia/Ho_Chi_Minh"),
        "start": days[0].isoformat(),
        "end": (days[-1] + timedelta(days=1)).isoformat(),
        "prices": [
            {
                "date": day.isoformat(),
                "price": str(overrides[day].price if day in overrides else room.base_price),
                "stopSell": overrides[day].stop_sell if day in overrides else False,
                "source": "daily" if day in overrides else "base",
            }
            for day in days
        ],
    }
    identity = [result, connection.inventory_revision, mapping.id, mapping.remote_room_type_id]
    result["revision"] = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return result


def price_input(value):
    if not isinstance(value, str):
        invalid("Giá phải là chuỗi số thập phân, không dùng số dạng 1e3.")
    if not re.fullmatch("[0-9]{1,15}(?:\\.[0-9]{1,4})?", value):
        invalid("Giá phải là số dương, tối đa 4 chữ số thập phân.")
    amount = money_value(value)
    if amount <= 0:
        invalid("Giá gửi OTA phải lớn hơn 0. Thiết lập này giữ nguyên trạng thái dừng bán.")
    return amount


def changes_input(data, days):
    mode = data.get("mode")
    if not isinstance(mode, str) or mode not in {"daily", "weekly"}:
        invalid()
    changes = data.get("prices")
    if not isinstance(changes, list) or not 1 <= len(changes) <= (730 if mode == "daily" else 7):
        invalid("Nhập ít nhất một giá áp dụng.")
    values = {}
    for row in changes:
        field = "date" if mode == "daily" else "weekday"
        if not isinstance(row, dict) or set(row) != {field, "price"}:
            invalid()
        key = parse_date(row[field]) if mode == "daily" else row[field]
        if mode == "weekly" and (type(key) is not int or not 1 <= key <= 7):
            invalid("Thứ trong tuần phải từ 1 (Thứ Hai) đến 7 (Chủ nhật).")
        if key in values or (mode == "daily" and key not in days):
            invalid("Ngày/thứ bị trùng hoặc nằm ngoài khoảng áp dụng.")
        values[key] = price_input(row["price"])
    targets = {
        day: values[key]
        for day in days
        if (key := (day if mode == "daily" else day.isoweekday())) in values
    }
    if not targets:
        invalid("Không có ngày nào khớp các thứ đã chọn.")
    return targets


def handle_rate_schedule_get(tenant_id, rate_plan_id):
    data = query_values({"environment", "propertyId", "start", "end"})
    days = schedule_days(data.get("start"), data.get("end"))
    connection, mapping, room, plan, currency = target(tenant_id, rate_plan_id, data)
    return schedule_json(connection, mapping, room, plan, currency, days)


def handle_rate_schedule_put(tenant_id, rate_plan_id):
    query_values(set())
    data = runtime().payload()
    if (
        set(data)
        != {"environment", "propertyId", "start", "end", "revision", "mode", "prices", "confirm"}
        or data["confirm"] is not True
    ):
        invalid("Xem trước và xác nhận phạm vi giá trước khi lưu.")
    days = schedule_days(data["start"], data["end"])
    changes = changes_input(data, days)
    connection, mapping, room, plan, currency = target(tenant_id, rate_plan_id, data)
    current = schedule_json(connection, mapping, room, plan, currency, days)
    if (
        not isinstance(data["revision"], str)
        or not re.fullmatch("[0-9a-f]{64}", data["revision"])
        or (not hmac.compare_digest(data["revision"], current["revision"]))
    ):
        raise ApiError(
            409,
            "channel_prices_changed",
            "Giá hoặc ghép nối đã thay đổi. Tải lại và xem trước lần nữa.",
        )
    model = DailyPlanRate if isinstance(room, RoomRatePlan) else DailyRate
    target_column = model.rate_plan_id if isinstance(room, RoomRatePlan) else model.room_type_id
    overrides = {
        row.date: row
        for row in db.session.scalars(
            select(model).where(
                model.tenant_id == tenant_id, target_column == room.id, model.date.in_(changes)
            )
        )
    }
    changed = []
    for day, amount in changes.items():
        row = overrides.get(day)
        if row is None:
            row = model(
                id=uid(),
                tenant_id=tenant_id,
                **{"rate_plan_id": room.id}
                if isinstance(room, RoomRatePlan)
                else {"room_type_id": room.id},
                date=day,
                price=amount,
                stop_sell=False,
            )
            db.session.add(row)
        elif row.price == amount:
            continue
        else:
            row.price = amount
        changed.append(day)
    db.session.flush()
    first = last = None
    for day in [*sorted(changed), None]:
        if first is not None and day != last + timedelta(days=1):
            audit(
                "rates.saved",
                "room_type",
                mapping.room_type_id,
                {
                    "start": first.isoformat(),
                    "end": (last + timedelta(days=1)).isoformat(),
                    "ratePlanId": rate_plan_id,
                    "mode": data["mode"],
                },
            )
            first = None
        if day is not None:
            first = first or day
            last = day
    return {
        "savedDays": len(changed),
        "currency": currency,
        "syncStatus": "paused"
        if not connection.active
        else "pending"
        if connection.inventory_reconciled_at
        else "reconciliation_required",
        "otaDeliveryVerified": False,
    }
