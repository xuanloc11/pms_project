"""Exercise tenant predicates using a private SQLite schema, without PostgreSQL locks/RLS."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from pms_api.catalog import application as catalog
from tests.application_fixture import ApplicationCase


class CatalogTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.session = self.sqlite(
            catalog,
            catalog.Master,
            catalog.RoomType,
            catalog.PhysicalRoom,
            catalog.DailyRate,
            catalog.RoomBlock,
        )
        self.quota = self.stub(catalog, "ensure_quota")
        self.refresh = self.stub(catalog, "refresh_existing_inventory")
        self.audit = self.stub(catalog, "audit")
        self.booked = self.stub(catalog, "active_reservations", return_value=False)
        for tenant in ("hotel", "other"):
            self.session.add(
                catalog.RoomType(
                    id=tenant, tenant_id=tenant, name="Suite", floor="1", base_price=90
                )
            )
            self.session.add(
                catalog.PhysicalRoom(id=tenant, tenant_id=tenant, room_type_id=tenant, number="101")
            )
        self.session.flush()

    def test_replace_room_list_accounts_for_net_quota_and_preserves_other_tenant(self):
        data = dict(
            id="hotel", roomNumbers=["102", "103"], capacity=4, price="95.5", floor="2", code="S"
        )
        body = catalog.save_master("hotel", "roomTypes", data, updating=True)
        self.assertEqual((body["capacity"], Decimal(body["price"])), (4, Decimal("95.5")))
        self.quota.assert_called_once_with("hotel", "rooms", 1, require_registration=True)
        rows = self.session.scalars(
            select(catalog.PhysicalRoom).where(catalog.PhysicalRoom.active)
        ).all()
        self.assertEqual(
            {(r.tenant_id, r.number, r.floor) for r in rows},
            {("other", "101", None), ("hotel", "102", "2"), ("hotel", "103", "2")},
        )

    def test_new_type_reassigns_existing_room_and_refreshes_both_types(self):
        body = catalog.save_room_type("hotel", dict(name="Family", roomNumbers=["101"], floor="A"))
        self.assertEqual(self.session.get(catalog.PhysicalRoom, "hotel").room_type_id, body["id"])
        self.refresh.assert_called_once_with("hotel", sorted(["hotel", body["id"]]))

    def test_cannot_edit_foreign_type_or_assign_foreign_bed(self):
        self.assert_error(
            404, "NOT_FOUND", catalog.save_room_type, "hotel", {"id": "other"}, updating=True
        )
        self.assert_error(
            422,
            "VALIDATION_ERROR",
            catalog.save_room_type,
            "hotel",
            dict(id="hotel", bedTypeId="other"),
        )
        self.assert_error(
            404,
            "NOT_FOUND",
            catalog.save_physical_room,
            "hotel",
            dict(number="201", typeId="other"),
        )

    def test_invalid_capacity_duplicate_numbers_and_code(self):
        for changes in (dict(capacity=True), dict(capacity=51), dict(roomNumbers=["101", "101"])):
            self.assert_error(
                422,
                "VALIDATION_ERROR",
                catalog.save_room_type,
                "hotel",
                dict(id="hotel", **changes),
            )
        catalog.save_room_type("hotel", dict(name="Small", code="S"))
        self.assert_error(
            409,
            "ROOM_TYPE_CODE_EXISTS",
            catalog.save_room_type,
            "hotel",
            dict(id="hotel", code="S"),
        )

    def test_reserved_room_cannot_be_removed_closed_or_blocked(self):
        self.booked.return_value = True
        for change in (dict(active=False), dict(roomNumbers=[])):
            self.assert_error(
                409, "ROOM_HAS_BOOKING", catalog.save_room_type, "hotel", dict(id="hotel", **change)
            )
        self.assert_error(
            409,
            "ROOM_HAS_BOOKING",
            catalog.save_physical_room,
            "hotel",
            dict(number="101", condition="maintenance"),
        )
        self.data.update(room="101", start="2026-05-01", end="2026-05-03", reason="paint")
        self.assert_error(409, "ROOM_HAS_BOOKING", catalog.handle_add_room_block, "hotel")
        self.booked.assert_called_with(["hotel"], start=date(2026, 5, 1), end=date(2026, 5, 3))
        self.assertTrue(self.session.get(catalog.PhysicalRoom, "hotel").active)

    def test_room_inherits_floor_and_inspection_requires_workflow(self):
        body = catalog.save_master(
            "hotel", "rooms", dict(number="102", typeId="hotel", area="North")
        )
        self.assertEqual((body["floor"], body["area"], body["condition"]), ("1", "North", "clean"))
        self.quota.assert_called_once_with("hotel", "rooms")
        self.assert_error(
            409,
            "task_workflow_required",
            catalog.save_physical_room,
            "hotel",
            dict(number="102", condition="inspection"),
        )

    def test_block_reduces_capacity_only_during_half_open_interval(self):
        self.data.update(room="101", start="2026-05-01", end="2026-05-03", reason="paint")
        body, status = catalog.handle_add_room_block("hotel")
        self.assertEqual((status, body["room"]), (201, "101"))
        self.assertEqual(
            [catalog.capacity_for("hotel", "hotel", date(2026, 5, i)) for i in (1, 2, 3)], [0, 0, 1]
        )
        self.assert_error(404, "NOT_FOUND", catalog.handle_delete_room_block, "other", body["id"])
        self.assertEqual(catalog.handle_delete_room_block("hotel", body["id"]), {"deleted": True})
        self.assertEqual(catalog.capacity_for("hotel", "hotel", date(2026, 5, 1)), 1)

    def test_stop_sale_preserves_existing_rate_and_defaults_new_day(self):
        self.data.update(roomTypeId="hotel", start="2026-05-01", end="2026-05-02", price="105")
        catalog.handle_save_rates("hotel")
        del self.data["price"]
        self.data.update(stopSell=True, end="2026-05-03")
        rows = catalog.handle_save_rates("hotel")["rates"]
        self.assertEqual(
            [(r["date"], Decimal(r["price"]), r["stopSell"]) for r in rows],
            [("2026-05-01", 105, True), ("2026-05-02", 90, True)],
        )

    def test_service_updates_preserve_price_and_reject_cross_tenant_writes(self):
        item = catalog.save_master(
            "hotel", "services", dict(name="Lunch", price="12.5", tax="5", unit="plate")
        )
        body = catalog.save_master(
            "hotel", "services", dict(id=item["id"], active=False), updating=True
        )
        self.assertFalse(body["active"])
        self.assertEqual(Decimal(body["price"]), Decimal("12.5"))
        self.assert_error(
            404,
            "NOT_FOUND",
            catalog.save_master,
            "other",
            "services",
            dict(id=item["id"], price="0"),
            updating=True,
        )
        self.assert_error(
            422,
            "VALIDATION_ERROR",
            catalog.save_master,
            "hotel",
            "services",
            dict(id=item["id"], tax="101"),
        )

    def test_commission_rules_require_enabled_type_in_same_hotel(self):
        item = catalog.save_master("hotel", "commissionTypes", dict(name="Agency"))
        data = dict(name="Online", typeId=item["id"])
        self.assert_error(
            422, "VALIDATION_ERROR", catalog.save_master, "other", "commissionRules", data
        )
        self.assertEqual(
            catalog.save_master("hotel", "commissionRules", data)["typeId"], item["id"]
        )
        catalog.save_master("hotel", "commissionTypes", dict(id=item["id"], active=False))
        self.assert_error(
            422,
            "VALIDATION_ERROR",
            catalog.save_master,
            "hotel",
            "commissionRules",
            dict(data, name="New"),
        )
