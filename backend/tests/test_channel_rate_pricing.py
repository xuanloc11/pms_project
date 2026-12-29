"""Daily/weekday rate-plan popup contracts use local prices and durable ARI intent."""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import UUID

from sqlalchemy import func, select

from pms_api.catalog.models import DailyRate, RoomType
from pms_api.channels.models import ChannelConnection, ChannelJob, ChannelMapping
from pms_api.core_models import Tenant, utcnow
from pms_api.extensions import db
from pms_api.security import ApiError, set_context
from tests.test_channex_remote import PROPERTY, RATE, ROOM
from tests.test_tenant_remote_channels import TenantRemoteChannelFixture


class RateScheduleTests(TenantRemoteChannelFixture):
    def setUp(self):
        super().setUp()
        for patcher in (
            patch(
                "pms_api.channels.rate_pricing_application.channel_adapter",
                return_value=self.provider,
            ),
            patch(
                "pms_api.channels.rate_pricing_application.business_date",
                return_value=date(2028, 2, 26),
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.get(Tenant, self.tenant_id).settings = {"currency": "USD"}
            connection = db.session.scalar(select(ChannelConnection))
            connection.active, connection.inventory_reconciled_at = True, utcnow()
            db.session.add(
                ChannelMapping(
                    tenant_id=self.tenant_id,
                    room_type_id="rt-a",
                    remote_room_type_id=ROOM,
                    remote_rate_plan_id=RATE,
                )
            )
            db.session.commit()
        self.path = f"/channels/rate-plans/{RATE}/prices"
        self.scope = {
            "environment": "staging",
            "propertyId": PROPERTY,
            "start": "2028-02-26",
            "end": "2028-03-11",
        }

    def read(self, **kwargs):
        return self.request("get", self.path + "?" + urlencode(self.scope), **kwargs)

    def save(self, mode="daily", prices=None, **kwargs):
        state = self.read()
        self.assertEqual(state.status_code, 200, state.json)
        body = {
            **self.scope,
            "revision": state.json["revision"],
            "mode": mode,
            "prices": prices or [{"date": "2028-02-29", "price": "123.4567"}],
            "confirm": True,
        }
        return self.request("put", self.path, json=body, **kwargs)

    def local_prices(self):
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            return {
                row.date.isoformat(): (row.price, row.stop_sell)
                for row in db.session.scalars(select(DailyRate))
            }

    def test_daily_prices_are_exact_preserve_stop_sell_and_enqueue_only_affected_ranges(self):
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
        result = self.save(
            prices=[
                {"date": "2028-02-29", "price": "123.4567"},
                {"date": "2028-03-02", "price": "987654321012.34"},
            ]
        )
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["savedDays"], 2)
        self.assertEqual(result.json["syncStatus"], "pending")
        self.assertFalse(result.json["otaDeliveryVerified"])
        self.assertEqual(
            self.local_prices(),
            {
                "2028-02-29": (Decimal("123.4567"), True),
                "2028-03-02": (Decimal("987654321012.34"), False),
            },
        )
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            jobs = list(db.session.scalars(select(ChannelJob).where(ChannelJob.kind == "push_ari")))
            self.assertEqual(
                {(row.payload["start"], row.payload["end"]) for row in jobs},
                {("2028-02-29", "2028-03-01"), ("2028-03-02", "2028-03-03")},
            )
        self.assertEqual(self.writes(), [])
        self.provider.push_restrictions.assert_not_called()
        self.provider.push_availability.assert_not_called()

    def test_weekly_prices_expand_iso_weekdays_and_leave_unselected_days_unchanged(self):
        result = self.save(
            "weekly", [{"weekday": 1, "price": "150"}, {"weekday": 7, "price": "225.25"}]
        )
        self.assertEqual(result.status_code, 200, result.json)
        expected = {}
        for offset in range(14):
            day = date(2028, 2, 26) + timedelta(days=offset)
            if day.isoweekday() in {1, 7}:
                expected[day.isoformat()] = (
                    Decimal("150" if day.isoweekday() == 1 else "225.25"),
                    False,
                )
        self.assertEqual(self.local_prices(), expected)
        self.assertNotIn(self.scope["end"], self.local_prices())

    def test_current_prices_or_base_price_changes_invalidate_an_open_form(self):
        state = self.read().json
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.get(RoomType, "rt-a").base_price = 105
            db.session.commit()
        body = {
            **self.scope,
            "revision": state["revision"],
            "mode": "daily",
            "prices": [{"date": "2028-02-29", "price": "120"}],
            "confirm": True,
        }
        result = self.request("put", self.path, json=body)
        self.assertEqual(result.status_code, 409, result.json)
        self.assertEqual(result.json["error"]["code"], "channel_prices_changed")
        self.assertEqual(self.local_prices(), {})

    def test_invalid_partial_batch_has_no_price_changes_or_outbox(self):
        state = self.read().json
        for changes in (
            {
                "prices": [
                    {"date": "2028-02-29", "price": "120"},
                    {"date": "2028-03-02", "price": "0"},
                ]
            },
            {"prices": [{"date": "2028-02-29", "price": 120.50}]},
            {"prices": [{"date": "2028-02-29", "price": "1e3"}]},
            {"prices": [{"date": "2028-02-29", "price": "1.00001"}]},
            {"prices": [{"date": "2028-03-11", "price": "120"}]},
            {"mode": "weekly", "prices": [{"weekday": True, "price": "120"}]},
            {
                "mode": "weekly",
                "prices": [{"weekday": 1, "price": "120"}, {"weekday": 1, "price": "140"}],
            },
            {"mode": {}},
            {"revision": "không hợp lệ"},
            {"confirm": False},
        ):
            with self.subTest(changes=changes):
                body = {
                    **self.scope,
                    "revision": state["revision"],
                    "mode": "daily",
                    "prices": [{"date": "2028-02-29", "price": "120"}],
                    "confirm": True,
                    **changes,
                }
                result = self.request("put", self.path, json=body)
                self.assertIn(result.status_code, {409, 422}, result.json)
                self.assertEqual(self.local_prices(), {})
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            self.assertEqual(db.session.scalar(select(func.count()).select_from(ChannelJob)), 0)

    def test_transaction_failure_rolls_back_prices_and_intent_together(self):
        with patch(
            "pms_api.channels.rate_pricing_application.audit",
            side_effect=ApiError(409, "fixture_conflict", "Synthetic rollback"),
        ):
            result = self.save()
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.local_prices(), {})

    def test_unreconciled_inventory_keeps_saved_prices_and_durable_held_range(self):
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.scalar(select(ChannelConnection)).inventory_reconciled_at = None
            db.session.commit()
        result = self.save()
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["syncStatus"], "reconciliation_required")
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            connection = db.session.scalar(select(ChannelConnection))
            self.assertEqual(connection.pending_ari_start, date(2028, 2, 29))
            self.assertEqual(connection.pending_ari_end, date(2028, 3, 1))
        self.assertTrue(self.local_prices())

    def test_scope_read_only_plans_and_unmapped_rates_never_write(self):
        prior_scope = dict(self.scope)
        self.scope["environment"] = "production"
        self.assertEqual(self.read().status_code, 409)
        self.scope = prior_scope
        self.assertEqual(
            self.request(
                "get", self.path.replace(RATE, str(UUID(int=987))) + "?" + urlencode(self.scope)
            ).status_code,
            409,
        )
        catalog = self.provider.catalog.side_effect

        def derived(resource, property_id):
            result = catalog(resource, property_id)
            if resource == "rate_plans":
                result[0]["attributes"]["rate_mode"] = "derived"
            return result

        self.provider.catalog.side_effect = derived
        self.assertEqual(self.read().status_code, 409)
        self.assertEqual(self.local_prices(), {})

    def test_roles_tenant_scope_and_csrf_are_enforced(self):
        client, headers = self.login("frontdesk@test.local")
        self.assertEqual(self.read(client=client, headers=headers).status_code, 200)
        self.assertEqual(self.save(client=client, headers=headers).status_code, 403)
        client, headers = self.login("owner-b@test.local")
        self.assertEqual(self.read(client=client, headers=headers).status_code, 403)
        self.assertEqual(self.save(headers={}).status_code, 403)
        self.assertEqual(self.local_prices(), {})

    def test_horizon_uses_730_local_calendar_days_and_includes_leap_day(self):
        self.scope["end"] = (date(2028, 2, 26) + timedelta(days=730)).isoformat()
        result = self.read()
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(len(result.json["prices"]), 730)
        self.assertIn("2028-02-29", [row["date"] for row in result.json["prices"]])
        self.scope["end"] = (date(2028, 2, 26) + timedelta(days=731)).isoformat()
        self.assertEqual(self.read().status_code, 422)

    def test_manager_support_saves_to_the_selected_hotel_without_membership(self):
        from tests.system_scope_fixture import grant_system_access

        grant_system_access(self, "manager")
        client, headers = self.login("manager@test.local")
        path = f"/api/admin/channex/tenants/{self.tenant_id}" + self.path
        state = self.request(
            "get", path + "?" + urlencode(self.scope), client=client, headers=headers
        )
        self.assertEqual(state.status_code, 200, state.json)
        body = {
            **self.scope,
            "revision": state.json["revision"],
            "confirm": True,
            "mode": "weekly",
            "prices": [{"weekday": 1, "price": "155.25"}],
        }
        saved = self.request("put", path, json=body, client=client, headers=headers)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(saved.json["savedDays"], 2)
        self.assertTrue(
            all(value[0] == Decimal("155.25") for value in self.local_prices().values())
        )
