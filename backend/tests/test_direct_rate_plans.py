from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from pms_api.bookings.models import Reservation, ReservationNight
from pms_api.catalog.models import DailyPlanRate, DailyRate, RoomRatePlan
from pms_api.core_models import AuditLog
from pms_api.extensions import db
from pms_api.security import set_context
from tests.domain_fixture import DomainTestCase


class DirectRatePlanTests(DomainTestCase):
    def test_reservation_date_edit_retains_hotel_plan_and_can_switch_to_default(self):
        plan_id = self.plan()
        response = self.request(
            "post",
            "/reservations",
            json={
                "guest": "Hotel plan edit",
                "rooms": ["101"],
                "checkIn": "2030-01-01",
                "checkOut": "2030-01-02",
                "ratePlanIds": {"rt-a": plan_id},
            },
        )
        self.assertEqual(response.status_code, 201, response.json)
        booking = response.json
        extended = self.request(
            "patch",
            f"/reservations/{booking['id']}",
            json={
                "checkOut": "2030-01-03",
                "expectedVersion": booking["version"],
            },
        )
        self.assertEqual(extended.status_code, 200, extended.json)
        self.assertEqual(Decimal(extended.json["total"]), Decimal("350.2468"))
        switched = self.request(
            "patch",
            f"/reservations/{booking['id']}",
            json={
                "ratePlanIds": {},
                "expectedVersion": extended.json["version"],
            },
        )
        self.assertEqual(switched.status_code, 200, switched.json)
        self.assertEqual(Decimal(switched.json["total"]), Decimal("200"))
        self.assertEqual(switched.json["pricingSnapshot"]["hotelRatePlans"], {})

    def test_hotel_plan_can_sell_when_default_plan_is_stopped(self):
        plan_id = self.plan()
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.add(
                DailyRate(
                    tenant_id=self.tenant_id,
                    room_type_id="rt-a",
                    date=date(2030, 1, 1),
                    price=100,
                    stop_sell=True,
                )
            )
            db.session.commit()
        availability = self.request("get", "/availability?start=2030-01-01&end=2030-01-02")
        self.assertEqual(availability.status_code, 200, availability.json)
        item = availability.json["availability"][0]
        self.assertEqual(item["available"], 0)
        self.assertGreater(item["physicalAvailable"], 0)
        body = {"rooms": ["101"], "checkIn": "2030-01-01", "checkOut": "2030-01-02"}
        stopped = self.request("post", "/quote", json=body)
        self.assertEqual(stopped.status_code, 409, stopped.json)
        quoted = self.request("post", "/quote", json={**body, "ratePlanIds": {"rt-a": plan_id}})
        self.assertEqual(quoted.status_code, 200, quoted.json)
        self.assertEqual(Decimal(quoted.json["total"]), Decimal("175.1234"))

    def test_stay_extension_uses_hotel_plan_and_retains_booked_nights(self):
        plan_id = self.plan()
        today = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        response = self.request(
            "post",
            "/reservations",
            json={
                "guest": "Hotel plan extension",
                "rooms": ["101"],
                "checkIn": (today - timedelta(days=1)).isoformat(),
                "checkOut": (today + timedelta(days=1)).isoformat(),
                "ratePlanIds": {"rt-a": plan_id},
            },
        )
        self.assertEqual(response.status_code, 201, response.json)
        response = self.request(
            "post", f"/reservations/{response.json['id']}/status", json={"status": "IN_HOUSE"}
        )
        self.assertEqual(response.status_code, 200, response.json)
        booking = response.json
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.get(RoomRatePlan, plan_id).base_price = Decimal("250")
            db.session.commit()
        body = {
            "rooms": ["101"],
            "effectiveDate": today.isoformat(),
            "checkOut": (today + timedelta(days=2)).isoformat(),
            "expectedVersion": booking["version"],
        }
        preview = self.request(
            "post", f"/reservations/{booking['id']}/stay-change/preview", json=body
        )
        self.assertEqual(preview.status_code, 200, preview.json)
        self.assertEqual(Decimal(preview.json["total"]), Decimal("600.2468"))
        saved = self.request(
            "post",
            f"/reservations/{booking['id']}/stay-change",
            json={
                **body,
                "previewToken": preview.json["previewToken"],
                "reason": "Guest extends stay",
            },
            key="hotel-plan-extension",
        )
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(Decimal(saved.json["total"]), Decimal("600.2468"))

    def test_hotel_plan_daily_update_has_local_audit_instead_of_ota_intent(self):
        plan_id = self.plan()
        data = {
            "targetIds": [plan_id],
            "ranges": [
                {"start": "2030-01-01", "end": "2030-01-02", "weekdays": [1, 2, 3, 4, 5, 6, 7]}
            ],
            "cells": None,
            "adjustment": {"operation": "set", "unit": "amount", "value": "250"},
        }
        preview = self.request("post", "/rates/bulk/preview", json=data)
        self.assertEqual(preview.status_code, 200, preview.json)
        saved = self.request(
            "put",
            "/rates/bulk",
            json={"input": data, "revision": preview.json["revision"], "confirm": True},
        )
        self.assertEqual(saved.status_code, 200, saved.json)
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            events = list(db.session.scalars(select(AuditLog.event)))
            self.assertIn("rate_plan_prices.saved", events)
            self.assertNotIn("rates.saved", events)

    def test_invalid_plan_selection_never_silently_uses_default_price(self):
        for value in (False, [], "", {"rt-a": True}, {"rt-a": ""}, {"rt-a": " "}):
            with self.subTest(value=value):
                response = self.request(
                    "post",
                    "/quote",
                    json={
                        "rooms": ["101"],
                        "checkIn": "2030-01-01",
                        "checkOut": "2030-01-02",
                        "ratePlanIds": value,
                    },
                )
                self.assertEqual(response.status_code, 422, response.json)

    def plan(self, channel="Direct"):
        response = self.request(
            "post",
            "/rate-plans",
            json={
                "roomTypeId": "rt-a",
                "channel": channel,
                "name": "Hotel special " + channel,
                "price": "175.1234",
            },
        )
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["id"]

    def test_direct_quote_and_booking_freeze_selected_hotel_plan(self):
        plan_id = self.plan()
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.add(
                DailyPlanRate(
                    tenant_id=self.tenant_id,
                    rate_plan_id=plan_id,
                    date=date(2030, 1, 1),
                    price=Decimal("150.1234"),
                    stop_sell=False,
                )
            )
            db.session.commit()
        body = {
            "rooms": ["101"],
            "checkIn": "2030-01-01",
            "checkOut": "2030-01-03",
            "ratePlanIds": {"rt-a": plan_id},
            "guest": "Direct fixture",
            "source": "Direct",
        }
        preview = self.request("post", "/quote", json=body)
        self.assertEqual(preview.status_code, 200, preview.json)
        self.assertEqual(Decimal(preview.json["total"]), Decimal("325.2468"))
        saved = self.request("post", "/reservations", json=body)
        self.assertEqual(saved.status_code, 201, saved.json)
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            reservation = db.session.scalar(select(Reservation))
            self.assertEqual(reservation.pricing_snapshot["hotelRatePlans"]["rt-a"]["id"], plan_id)
            db.session.get(RoomRatePlan, plan_id).base_price = 999
            db.session.commit()
            set_context(self.owner_id, self.tenant_id)
            nights = list(
                db.session.scalars(select(ReservationNight).order_by(ReservationNight.date))
            )
            self.assertEqual(
                [night.price for night in nights], [Decimal("150.1234"), Decimal("175.1234")]
            )

    def test_ota_plan_cannot_price_a_direct_booking(self):
        plan_id = self.plan("Booking.com")
        response = self.request(
            "post",
            "/quote",
            json={
                "rooms": ["101"],
                "checkIn": "2030-01-01",
                "checkOut": "2030-01-02",
                "ratePlanIds": {"rt-a": plan_id},
            },
        )
        self.assertEqual(response.status_code, 422, response.json)
        plans = self.request("get", "/rate-plans/direct")
        self.assertEqual(plans.status_code, 200)
        self.assertEqual(plans.json["ratePlans"], [])

    def test_stopped_hotel_plan_cannot_be_booked_and_never_links_to_ota(self):
        plan_id = self.plan()
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.add(
                DailyPlanRate(
                    tenant_id=self.tenant_id,
                    rate_plan_id=plan_id,
                    date=date(2030, 1, 1),
                    price=100,
                    stop_sell=True,
                )
            )
            db.session.commit()
        response = self.request(
            "post",
            "/quote",
            json={
                "rooms": ["101"],
                "checkIn": "2030-01-01",
                "checkOut": "2030-01-02",
                "ratePlanIds": {"rt-a": plan_id},
            },
        )
        self.assertEqual(response.status_code, 409, response.json)
        response = self.request(
            "post",
            "/rate-plans",
            json={
                "roomTypeId": "rt-a",
                "channel": "Direct",
                "name": "Bad link",
                "price": "100",
                "remoteRatePlanId": "fixture",
            },
        )
        self.assertEqual(response.status_code, 422, response.json)
