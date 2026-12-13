"""Client quick entry uses exact prices, explicit preview and one atomic tenant transaction."""

from copy import deepcopy
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import func, select

from pms_api.catalog.models import DailyPlanRate, DailyRate, RoomType
from pms_api.channels.models import ChannelJob
from pms_api.core_models import AuditLog
from pms_api.extensions import db
from pms_api.security import set_context
from tests.domain_fixture import DomainTestCase


class RateBulkTests(DomainTestCase):
    def test_independent_plans_share_room_inventory_but_not_prices(self):
        identifiers = []
        for name, channel, price in [
            ("Rate Booking", "Booking.com", "150"),
            ("Rate Agoda", "Agoda", "200"),
        ]:
            response = self.request(
                "post",
                "/rate-plans",
                json={"roomTypeId": "rt-a", "name": name, "channel": channel, "price": price},
            )
            self.assertEqual(response.status_code, 200, response.json)
            identifiers.append(response.json["id"])
        self.input.pop("roomTypeIds")
        self.input["targetIds"] = [identifiers[0]]
        self.input["adjustment"] = {"operation": "set", "unit": "amount", "value": "175.1234"}
        self.assertEqual(self.save().status_code, 200)
        response = self.request("get", "/rates?start_date=2028-02-28&end_date=2028-02-29")
        self.assertEqual(response.status_code, 200, response.json)
        prices = {row["ratePlanId"]: row["price"] for row in response.json["planRates"]}
        self.assertEqual(Decimal(prices[identifiers[0]]), Decimal("175.1234"))
        self.assertEqual(Decimal(prices[identifiers[1]]), Decimal("200"))
        self.assertEqual(self.prices(), {}, "Walk-in source remains unchanged")
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            self.assertEqual(db.session.scalar(select(func.count()).select_from(DailyPlanRate)), 5)

    def setUp(self):
        super().setUp()
        self.input = {
            "roomTypeIds": ["rt-a"],
            "ranges": [{"start": "2028-02-28", "end": "2028-03-04", "weekdays": list(range(1, 8))}],
            "adjustment": {"operation": "increase", "unit": "percent", "value": "12.5"},
            "cells": None,
        }

    def preview(self, value=None):
        return self.request("post", "/rates/bulk/preview", json=value or self.input)

    def save(self, preview=None, value=None):
        result = preview or self.preview()
        self.assertEqual(result.status_code, 200, result.json)
        return self.request(
            "put",
            "/rates/bulk",
            json={
                "input": value or self.input,
                "revision": result.json["revision"],
                "confirm": True,
            },
        )

    def prices(self):
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            return {
                row.date.isoformat(): (row.price, row.stop_sell)
                for row in db.session.scalars(select(DailyRate))
            }

    def test_preview_is_read_only_and_overlapping_ranges_apply_percentage_once(self):
        self.input["ranges"].append(deepcopy(self.input["ranges"][0]))
        preview = self.preview()
        self.assertEqual(preview.status_code, 200, preview.json)
        self.assertEqual(len(preview.json["changes"]), 5)
        self.assertTrue(all(row["nextPrice"] == "112.5000" for row in preview.json["changes"]))
        self.assertEqual(self.prices(), {})
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            self.assertEqual(db.session.scalar(select(func.count()).select_from(ChannelJob)), 0)
        result = self.save(preview)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["savedCells"], 5)
        self.assertFalse(result.json["otaDeliveryVerified"])
        self.assertTrue(all(value[0] == Decimal("112.5000") for value in self.prices().values()))

    def test_exact_set_preserves_stop_sell_and_only_selected_dates(self):
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.add(
                DailyRate(
                    tenant_id=self.tenant_id,
                    room_type_id="rt-a",
                    date=date(2028, 2, 29),
                    price=100,
                    stop_sell=True,
                )
            )
            db.session.commit()
        self.input["cells"] = [{"roomTypeId": "rt-a", "date": "2028-02-29"}]
        self.input["adjustment"] = {"operation": "set", "unit": "amount", "value": "123.4567"}
        result = self.save()
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.prices(), {"2028-02-29": (Decimal("123.4567"), True)})
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            events = list(
                db.session.scalars(select(AuditLog).where(AuditLog.event == "rates.saved"))
            )
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].details["start"], "2028-02-29")
            self.assertEqual(events[0].details["end"], "2028-03-01")

    def test_stale_preview_and_repeated_relative_save_cannot_apply_twice(self):
        preview = self.preview()
        self.assertEqual(self.save(preview).status_code, 200)
        result = self.save(preview)
        self.assertEqual(result.status_code, 409, result.json)
        self.assertEqual(result.json["error"]["code"], "rate_bulk_changed")
        self.assertTrue(all(value[0] == Decimal("112.5000") for value in self.prices().values()))

    def test_invalid_room_dates_money_and_weekdays_never_write(self):
        for changes in (
            {"roomTypeIds": ["rt-b"]},
            {"roomTypeIds": ["rt-a", "rt-a"]},
            {"ranges": [{"start": "2028-02-30", "end": "2028-03-04", "weekdays": [1]}]},
            {"ranges": [{"start": "2028-02-28", "end": "2028-03-04", "weekdays": []}]},
            {"ranges": [{"start": "2028-02-28", "end": "2028-03-04", "weekdays": [True]}]},
            {"adjustment": {"operation": "decrease", "unit": "percent", "value": "100"}},
            {"adjustment": {"operation": "set", "unit": "amount", "value": "0"}},
            {"adjustment": {"operation": "set", "unit": "amount", "value": "1e3"}},
            {"adjustment": {"operation": "set", "unit": "amount", "value": "0.00001"}},
        ):
            with self.subTest(changes=changes):
                result = self.preview({**self.input, **changes})
                self.assertEqual(result.status_code, 422, result.json)
                self.assertEqual(self.prices(), {})

    def test_sunday_filter_rounding_and_atomic_validation_across_rooms(self):
        self.input["ranges"] = [{"start": "2028-03-04", "end": "2028-03-07", "weekdays": [7]}]
        self.input["adjustment"] = {"operation": "decrease", "unit": "amount", "value": "0.0001"}
        result = self.save()
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.prices(), {"2028-03-05": (Decimal("99.9999"), False)})
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.add(
                RoomType(id="small", tenant_id=self.tenant_id, name="Small", base_price=1)
            )
            db.session.commit()
        self.input["roomTypeIds"].append("small")
        self.input["adjustment"]["value"] = "10"
        self.assertEqual(self.preview().status_code, 422)
        self.assertEqual(self.prices(), {"2028-03-05": (Decimal("99.9999"), False)})

    def test_role_and_tenant_checks_apply_to_preview_and_save(self):
        frontdesk, headers = self.login("frontdesk@test.local")
        result = self.request(
            "post", "/rates/bulk/preview", json=self.input, client=frontdesk, headers=headers
        )
        self.assertEqual(result.status_code, 403)
        result = self.request(
            "post", f"/api/tenants/{self.other_tenant_id}/rates/bulk/preview", json=self.input
        )
        self.assertEqual(result.status_code, 403)

    def test_audit_failure_rolls_back_every_price(self):
        preview = self.preview()
        with patch(
            "pms_api.catalog.rate_bulk_application.audit",
            side_effect=RuntimeError("Synthetic outbox failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.save(preview)
        self.assertEqual(self.prices(), {})
