"""Snapshot quick answers must be tenant/role scoped and perform no new IO."""

import copy
import json
import unittest
from datetime import UTC, datetime

from pms_api.chatbot.workspace import workspace_context


class ChatbotWorkspaceTests(unittest.TestCase):
    now = datetime(2026, 12, 13, 0, 30, tzinfo=UTC)

    def snapshot(self):
        return {
            "settings": {"timezone": "Asia/Ho_Chi_Minh", "currency": "VND"},
            "features": dict.fromkeys(
                ["ROOM_DIAGRAM", "RESERVATION_VIEW", "HOUSEKEEPING", "REPORTS_BASIC"], True
            ),
            "rooms": [
                {"id": str(n), "condition": condition, "active": n != 6}
                for n, condition in enumerate(
                    ["clean", "dirty", "inspection", "maintenance", "clean", "clean", "clean"]
                )
            ],
            "bookings": [
                {
                    "status": "IN_HOUSE",
                    "checkIn": "2026-12-12",
                    "checkOut": "2026-12-13",
                    "rooms": ["0"],
                    "guest": "PRIVATE_GUEST",
                },
                {
                    "status": "CONFIRMED",
                    "checkIn": "2026-12-13",
                    "checkOut": "2026-12-14",
                    "rooms": ["1"],
                },
                {
                    "status": "CANCELLED",
                    "checkIn": "2026-12-13",
                    "checkOut": "2026-12-14",
                    "rooms": ["2"],
                },
            ],
            "roomBlocks": [{"room": "4", "start": "2026-12-13", "end": "2026-12-14"}],
            "guests": [{"identityNumber": "PRIVATE_ID", "email": "PRIVATE_EMAIL"}],
        }

    def project(self, snapshot=None, role="HOTEL_OWNER"):
        return workspace_context(
            snapshot or self.snapshot(),
            tenant_id="hotel-a",
            actor_id="actor-a",
            role=role,
            now=self.now,
        )

    def test_counts_distinguish_booking_units_rooms_and_half_open_nights(self):
        value = self.project()
        self.assertEqual(
            value["metrics"],
            {
                "roomsTotal": 6,
                "roomsMaintenance": 1,
                "roomsDirty": 1,
                "roomsClean": 3,
                "roomsInspection": 1,
                "bookingsInHouse": 1,
                "arrivalsToday": 1,
                "departuresToday": 1,
                "roomsBookableTonight": 3,
            },
        )
        self.assertEqual(
            value["reportPeriod"], {"start": "2026-12-06", "end": "2026-12-13", "currency": "VND"}
        )

    def test_no_guest_data_or_arbitrary_snapshot_fields_are_projected(self):
        value = json.dumps(self.project())
        self.assertNotIn("PRIVATE", value)
        self.assertNotIn("guests", value)
        self.assertNotIn("bookings", self.project())

    def test_housekeeping_does_not_gain_booking_or_financial_metrics(self):
        value = self.project(role="HOUSEKEEPING")
        self.assertIn("roomsDirty", value["metrics"])
        self.assertNotIn("arrivalsToday", value["metrics"])
        self.assertNotIn("roomsBookableTonight", value["metrics"])
        self.assertIsNone(value["reportPeriod"])

    def test_feature_restrictions_remove_metrics_even_for_owner(self):
        snapshot = self.snapshot()
        snapshot["features"] = {}
        value = self.project(snapshot)
        self.assertEqual(value["metrics"], {})
        self.assertIsNone(value["reportPeriod"])

    def test_hotel_timezone_controls_today_and_expiration(self):
        snapshot = self.snapshot()
        snapshot["settings"]["timezone"] = "America/Los_Angeles"
        value = self.project(snapshot)
        self.assertEqual(value["businessDate"], "2026-12-12")
        self.assertEqual(value["expiresAt"], "2026-12-13T00:35:00+00:00")
        self.assertEqual(value["metrics"]["arrivalsToday"], 0)

    def test_per_room_stays_override_overall_booking_period(self):
        snapshot = self.snapshot()
        snapshot["bookings"][1]["roomStays"] = [
            {"room": "1", "start": "2026-12-14", "end": "2026-12-15"}
        ]
        self.assertEqual(self.project(snapshot)["metrics"]["roomsBookableTonight"], 4)

    def test_projection_does_not_mutate_original_snapshot(self):
        snapshot = self.snapshot()
        original = copy.deepcopy(snapshot)
        self.project(snapshot)
        self.assertEqual(snapshot, original)

    def test_extended_records_use_only_authorized_fields_without_guest_identity_or_secrets(self):
        snapshot = self.snapshot()
        snapshot["features"].update(CASHBOOK=True, ARI_MANAGEMENT=True, INVENTORY_WAREHOUSE=True)
        snapshot["masters"] = {
            "roomTypes": [{"id": "type-a", "name": "Deluxe", "price": "100.0000", "capacity": 2}],
            "services": [{"name": "Breakfast", "price": "20.0000", "apiKey": "PRIVATE_KEY"}],
            "funds": [{"name": "Cash", "currency": "VND", "accountNumber": "PRIVATE_BANK"}],
        }
        snapshot["stockBalances"] = [{"item": "Coffee", "quantity": "0.0000", "unit": "cup"}]
        snapshot["subscription"] = {"planName": "Pro", "status": "active", "apiKey": "PRIVATE_KEY"}
        snapshot["users"] = [{"name": "Operator", "role": "FRONT_DESK", "password": "PRIVATE_KEY"}]
        snapshot["bookings"][0].update(total="100.0000", currency="VND", notes="PRIVATE_NOTE")
        sections = self.project(snapshot)["sections"]
        self.assertEqual(sections["services"][0]["price"], "20.0000")
        self.assertEqual(sections["roomTypes"][0]["basePrice"], "100.0000")
        self.assertEqual(sections["stock"][0]["quantity"], "0.0000")
        self.assertEqual(sections["subscription"][0]["planName"], "Pro")
        self.assertNotIn("PRIVATE", json.dumps(sections))
        restricted = self.project(snapshot, role="HOUSEKEEPING")["sections"]
        for name in (
            "reservations",
            "services",
            "funds",
            "stock",
            "rates",
            "subscription",
            "users",
            "hotel",
        ):
            self.assertNotIn(name, restricted)
        for role in ("FRONT_DESK", "ACCOUNTANT"):
            self.assertNotIn("hotel", self.project(snapshot, role=role)["sections"])
            self.assertNotIn("users", self.project(snapshot, role=role)["sections"])
        self.assertNotIn("basePrice", restricted["roomTypes"][0])

    def test_access_version_changes_on_feature_revocation_but_not_normal_data_refresh(self):
        snapshot = self.snapshot()
        before = self.project(snapshot)["accessVersion"]
        snapshot["rooms"][0]["condition"] = "dirty"
        self.assertEqual(self.project(snapshot)["accessVersion"], before)
        snapshot["features"]["ROOM_DIAGRAM"] = False
        after = self.project(snapshot)
        self.assertNotEqual(after["accessVersion"], before)
        self.assertNotIn("rooms", after["sections"])
