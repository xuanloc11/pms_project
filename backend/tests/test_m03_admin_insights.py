from types import SimpleNamespace as Row
from unittest.mock import Mock
from uuid import UUID

from werkzeug.datastructures import MultiDict

from pms_api.admin import channex_airbnb_application as airbnb
from pms_api.admin import channex_insights_application as insights
from pms_api.admin import channex_remote_application as remote
from tests.application_fixture import ApplicationCase

HOTEL, OTHER, ROOM, PLAN = (str(UUID(int=i)) for i in range(1, 5))


class RemoteReadTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.port.request.args = MultiDict({"accountId": "hotel:hotel"})
        self.client = Mock(spec=["_request"])
        self.account = self.stub(insights, "account_client", return_value=("staging", self.client))
        self.stub(
            insights, "verify_property", return_value=dict(id=HOTEL, attributes={"currency": "USD"})
        )
        self.stub(
            insights,
            "catalog_options",
            return_value=dict(
                roomTypes=[dict(id=ROOM, name="Suite")],
                ratePlans=[dict(id=PLAN, roomTypeId=ROOM, name="Base", currency="USD")],
            ),
        )
        self.port.date_range = lambda: ("2026-01-01", "2026-01-02")

    def page(self, *rows):
        self.client._request.return_value = dict(
            data=list(rows), meta=dict(page=1, limit=25, total=len(rows))
        )

    def test_booking_view_normalizes_time_and_limits_customer_fields(self):
        attrs = dict(
            property_id=HOTEL,
            currency="USD",
            amount="123.45",
            rooms=[{}, {}],
            customer=dict(name=" An ", surname="Vo", email="private@example.org"),
            status="new",
            inserted_at="2026-01-02T02:00:00+07:00",
            arrival_date="2026-01-03",
            departure_date="2026-01-04",
        )
        self.page(dict(id=ROOM, attributes=attrs))
        row = insights.handle_remote_bookings(HOTEL)["bookings"][0]
        self.account.assert_called_with("hotel:hotel", action="channels.view")
        self.assertEqual(
            (row["guestName"], row["amount"], row["roomCount"]), ("An Vo", "123.45", 2)
        )
        self.assertEqual(row["createdAt"], "2026-01-01T19:00:00+00:00")
        self.assertNotIn("private@example.org", str(row))
        for update in [
            dict(property_id=OTHER),
            dict(currency="usd"),
            dict(amount="NaN"),
            dict(amount=True),
            dict(departure_date="2026-01-02"),
            dict(status="bad\n"),
        ]:
            self.page(dict(id=ROOM, attributes=dict(attrs, **update)))
            self.assert_error(
                502, "provider_invalid_response", insights.handle_remote_bookings, HOTEL
            )

    def test_channel_view_excludes_shared_properties_and_counts_unique_plans(self):
        attrs = dict(
            properties=[HOTEL],
            title="Example",
            channel="OTA",
            currency="USD",
            is_active=True,
            actions=["load_future_reservations"],
            rate_plans=[dict(rate_plan_id=PLAN)] * 2,
        )
        single = dict(id=ROOM, type="channel", attributes=attrs)
        shared = dict(id=PLAN, type="channel", attributes=dict(attrs, properties=[HOTEL, OTHER]))
        self.page(single, shared)
        rows = insights.handle_remote_channels(HOTEL)["channels"]
        self.assertEqual([(r["id"], r["mappedRateCount"]) for r in rows], [(ROOM, 1)])
        self.assertTrue(rows[0]["supportsLoadFutureReservations"])
        single["relationships"] = {"properties": {"data": [{"id": OTHER}]}}
        self.assert_error(502, "provider_invalid_response", insights.handle_remote_channels, HOTEL)

    def test_inventory_window_includes_last_day_and_preserves_unknown_availability(self):
        self.client._request.side_effect = [
            {"data": {ROOM: {"2026-01-01": None, "2026-01-02": 0}}},
            {"data": {PLAN: {"2026-01-02": {"rate": "45.25", "stop_sell": True}}}},
        ]
        body = insights.handle_remote_inventory(HOTEL)
        self.assertEqual(body["dates"], ["2026-01-01", "2026-01-02"])
        self.assertEqual(body["availability"][0]["values"], {"2026-01-01": None, "2026-01-02": 0})
        self.assertEqual(
            body["rates"][0]["values"]["2026-01-02"], dict(rate="45.25", stopSell=True)
        )
        self.assertTrue(all(call.args[0] == "GET" for call in self.client._request.call_args_list))

    def test_unmapped_or_out_of_window_provider_data_is_rejected(self):
        for raw in [{OTHER: {}}, {ROOM: {"2026-01-03": 1}}, {ROOM: {"2026-01-01": True}}]:
            self.client._request.side_effect = [{"data": raw}, {"data": {}}]
            self.assert_error(
                502, "provider_invalid_response", insights.handle_remote_inventory, HOTEL
            )

    def test_overlong_window_and_duplicate_filters_stop_before_credentials(self):
        self.port.date_range = lambda: ("2026-01-01", "2026-02-01")
        self.assert_error(422, "invalid_channex_window", insights.handle_remote_inventory, HOTEL)
        self.port.request.args.add("accountId", "other")
        self.assert_error(422, "invalid_query", insights.handle_remote_bookings, HOTEL)
        self.account.assert_not_called()

    def test_listing_capacity_uses_max_occupancy_and_rejects_duplicates(self):
        rows = [dict(id="unit-1", title="Suite", occupancies=[2, 4, 3])]
        self.client._request.return_value = {"data": {"listing_id_dictionary": {"values": rows}}}
        self.assertEqual(
            airbnb.listings(self.client, ROOM), [dict(id="unit-1", name="Suite", capacity=4)]
        )
        rows.append(rows[0])
        with self.assertRaises(insights.ProviderError):
            airbnb.listings(self.client, ROOM)
        self.assert_error(422, "invalid_airbnb_listing", airbnb.listing_id, "../bad")


class SupportAccountTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.port.request.method = "GET"
        self.session = self.stub(remote, "db").session
        self.access = self.stub(remote, "hotel_access")
        self.context = self.stub(remote, "set_context")
        self.stub(remote, "load_credentials", return_value={"apiKey": "x" * 40})
        self.factory = self.stub(remote, "channel_adapter")
        self.client = self.factory.return_value
        self.entity = dict(
            id=HOTEL,
            type="property",
            attributes=dict(title="Suite", currency="USD", timezone="UTC", country="VN"),
        )
        self.client.property.return_value = self.entity

    def test_hotel_source_must_be_linked_before_any_remote_read(self):
        self.session.scalar.side_effect = [Row(environment="staging"), None]
        _, client = remote.account_client("hotel:hotel")
        self.assert_error(403, "tenant_denied", remote.verify_property, client, OTHER)
        self.access.assert_called_once_with("hotel", "channels.view")
        self.context.assert_called_once_with("actor", "hotel", is_system=True, channel_support=True)
        client.property.assert_not_called()

    def test_property_access_rechecked_and_wrong_provider_identity_rejected(self):
        self.port.request.method = "POST"
        self.session.scalar.side_effect = [Row(environment="staging"), "linked", "linked"]
        environment, client = remote.account_client("hotel:hotel")
        self.assertEqual(environment, "staging")
        self.assertEqual(remote.verify_property(client, HOTEL), self.entity)
        self.access.assert_called_with("hotel", "channels.write")
        self.assertEqual(self.access.call_count, 2)
        self.client.property.return_value = dict(self.entity, id=OTHER)
        with self.assertRaises(insights.ProviderError):
            remote.verify_property(client, HOTEL)

    def test_unknown_sources_and_missing_key_fail_before_client_creation(self):
        self.port.config = {}
        for account, status, code in [
            (None, 422, "channex_account_required"),
            ("unknown", 404, "channex_account_not_found"),
            ("system:staging", 503, "credentials_unavailable"),
        ]:
            self.assert_error(status, code, remote.account_client, account)
        self.factory.assert_not_called()

    def test_property_view_only_exposes_linked_hotel_and_valid_geography(self):
        self.session.scalars.return_value = ["hotel"]
        self.session.execute.return_value.first.return_value = Row(id="hotel", name="My hotel")
        body = remote.property_json(self.entity, "staging")
        self.assertEqual(body["linkedHotel"], dict(tenantId="hotel", name="My hotel"))
        for update in [dict(country="vn"), dict(timezone="invalid/zone"), dict(currency="xx")]:
            with self.assertRaises(insights.ProviderError):
                remote.property_values(
                    dict(self.entity, attributes=dict(self.entity["attributes"], **update))
                )
