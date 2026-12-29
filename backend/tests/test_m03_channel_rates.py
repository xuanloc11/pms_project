from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from werkzeug.datastructures import MultiDict

from pms_api.channels import rate_pricing_application as rates
from tests.application_fixture import ApplicationCase

PLAN, PROPERTY, ROOM = (str(UUID(int=i)) for i in (1, 2, 3))


class ChannelRatesTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.session = self.sqlite(
            rates,
            rates.ChannelConnection,
            rates.ChannelMapping,
            rates.RoomType,
            rates.DailyRate,
            rates.DailyPlanRate,
            rates.RoomRatePlan,
        )
        self.connection = rates.ChannelConnection(
            tenant_id="hotel",
            environment="staging",
            property_id=PROPERTY,
            actor_id="actor",
            credential_ref="ref",
            webhook_secret_ref="secret-ref",
            active=True,
        )
        self.room = rates.RoomType(id="suite", tenant_id="hotel", name="Suite", base_price=90)
        self.mapping = rates.ChannelMapping(
            tenant_id="hotel",
            room_type_id="suite",
            remote_room_type_id=ROOM,
            remote_rate_plan_id=PLAN,
        )
        self.session.add_all([self.connection, self.mapping, self.room])
        self.stub(rates, "business_date", return_value=date(2026, 1, 5))
        self.stub(rates, "load_credentials", return_value={"apiKey": "fake"})
        self.client = self.stub(rates, "channel_adapter")
        self.plan = dict(
            title="Base",
            currency="VND",
            sell_mode="per_room",
            rate_mode="manual",
            options=[dict(occupancy=2, is_primary=True, rate="90")],
        )
        prop = {"data": {"id": PROPERTY}}
        self.catalog = {
            "room_types": [
                dict(
                    id=ROOM,
                    type="room_type",
                    attributes=dict(title="Suite", count_of_rooms=2),
                    relationships=dict(property=prop),
                )
            ],
            "rate_plans": [
                dict(
                    id=PLAN,
                    type="rate_plan",
                    attributes=self.plan,
                    relationships=dict(property=prop, room_type={"data": {"id": ROOM}}),
                )
            ],
        }
        self.client.return_value.catalog.side_effect = lambda resource, property_id: self.catalog[
            resource
        ]
        self.audit = self.stub(rates, "audit")
        self.query = dict(
            environment="staging", propertyId=PROPERTY, start="2026-01-05", end="2026-01-13"
        )

    def preview(self):
        self.port.request.args = MultiDict(self.query)
        result = rates.handle_rate_schedule_get("hotel", PLAN)
        self.port.request.args = MultiDict()
        self.data = dict(
            self.query,
            confirm=True,
            revision=result["revision"],
            mode="weekly",
            prices=[dict(weekday=1, price="110.25")],
        )
        return result

    def test_weekly_edit_only_updates_mondays_and_keeps_stop_sell(self):
        self.session.add(
            rates.DailyRate(
                tenant_id="hotel",
                room_type_id="suite",
                date=date(2026, 1, 5),
                price=80,
                stop_sell=True,
            )
        )
        before = self.preview()
        self.assertEqual([r["source"] for r in before["prices"]], ["daily"] + ["base"] * 7)
        body = rates.handle_rate_schedule_put("hotel", PLAN)
        self.assertEqual(
            (body["savedDays"], body["syncStatus"], body["otaDeliveryVerified"]),
            (2, "reconciliation_required", False),
        )
        self.assertEqual(
            [c.args[3]["end"] for c in self.audit.call_args_list], ["2026-01-06", "2026-01-13"]
        )
        after = self.preview()
        self.assertNotEqual(before["revision"], after["revision"])
        self.assertTrue(after["prices"][0]["stopSell"])
        self.assertEqual(
            [Decimal(r["price"]) for r in after["prices"]],
            [Decimal("110.25")] + [90] * 6 + [Decimal("110.25")],
        )
        self.assertEqual(rates.handle_rate_schedule_put("hotel", PLAN)["savedDays"], 0)
        self.assertEqual(self.audit.call_count, 2)

    def test_independent_plan_does_not_overwrite_room_price(self):
        self.session.add(
            rates.RoomRatePlan(
                tenant_id="hotel",
                room_type_id="suite",
                name="OTA",
                channel="OTA",
                environment="staging",
                property_id=PROPERTY,
                remote_rate_plan_id=PLAN,
                base_price=50,
            )
        )
        self.assertEqual(Decimal(self.preview()["prices"][0]["price"]), 50)
        self.data.update(mode="daily", prices=[dict(date="2026-01-06", price="75.125")])
        self.connection.active = False
        body = rates.handle_rate_schedule_put("hotel", PLAN)
        self.assertEqual((body["savedDays"], body["syncStatus"]), (1, "paused"))
        self.assertEqual(self.session.scalar(select(rates.DailyPlanRate)).price, Decimal("75.125"))
        self.assertIsNone(self.session.scalar(select(rates.DailyRate)))

    def test_mapping_or_inventory_changes_invalidate_preview(self):
        self.preview()
        self.connection.inventory_revision = "changed"
        self.assert_error(
            409, "channel_prices_changed", rates.handle_rate_schedule_put, "hotel", PLAN
        )
        self.plan["ui_read_only"] = True
        self.assert_error(
            409, "channel_rate_plan_unsupported", rates.handle_rate_schedule_put, "hotel", PLAN
        )
        self.assertIsNone(self.session.scalar(select(rates.DailyRate)))
        self.audit.assert_not_called()

    def test_invalid_targets_rejected_before_credentials(self):
        for tenant, code in [
            ("other", "channel_configuration_changed"),
            ("hotel", "channel_room_type_inactive"),
        ]:
            self.room.active = False
            self.assert_error(409, code, rates.target, tenant, PLAN, self.query)
        self.mapping.pause_requested = True
        self.assert_error(
            409, "channel_rate_source_required", rates.target, "hotel", PLAN, self.query
        )
        self.client.assert_not_called()

    def test_daily_and_weekly_input_boundaries(self):
        days = rates.schedule_days("2026-01-05", "2026-01-06")
        for price in ("1e3", "0", "1.00001", 10):
            self.assert_error(422, "invalid_rate_schedule", rates.price_input, price)
        for mode, prices in [
            ("weekly", [dict(weekday=True, price="1")]),
            ("weekly", [dict(weekday=7, price="1")]),
            ("daily", [dict(date="2026-01-05", price="5")] * 2),
            ("daily", [dict(date="2026-01-06", price="1")]),
        ]:
            self.assert_error(
                422,
                "invalid_rate_schedule",
                rates.changes_input,
                dict(mode=mode, prices=prices),
                days,
            )
        self.assert_error(
            422, "invalid_rate_schedule", rates.schedule_days, "2026-01-04", "2026-01-06"
        )

    def test_remote_price_requires_unique_primary_occupancy_and_matching_currency(self):
        self.plan["options"] *= 2
        self.assert_error(422, "provider_invalid_response", self.preview)
        self.plan["options"] = [dict(occupancy=1, is_primary=False)]
        self.assert_error(422, "provider_invalid_response", self.preview)
        self.plan["options"][0]["is_primary"] = True
        self.plan["currency"] = "USD"
        self.assert_error(409, "channel_rate_plan_unsupported", self.preview)

    def test_provider_cannot_mix_properties_or_return_negative_room_counts(self):
        room = self.catalog["room_types"][0]
        room["attributes"]["count_of_rooms"] = -1
        self.assert_error(422, "provider_invalid_response", self.preview)
        room["attributes"]["count_of_rooms"] = 1
        room["relationships"]["property"] = {"data": {"id": ROOM}}
        self.assert_error(422, "provider_invalid_response", self.preview)
