"""Money/stay invariants through application ports, without Flask or a database.

These tests do not establish SQL locking/RLS behavior; PostgreSQL integration
cases still own concurrency, unique constraints and committed replay semantics.
"""

import unittest
from contextlib import ExitStack
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as Row
from unittest.mock import Mock, patch

from common.errors import ApiError
from pms_api.bookings import application as booking
from pms_api.finance import application as finance
from pms_api.ports import use_runtime


class ApplicationMoneyTests(unittest.TestCase):
    def setUp(self):
        self.scope = ExitStack()
        self.addCleanup(self.scope.close)
        self.payload = {
            "expectedVersion": 1,
            "amount": "25.1234",
            "methodId": "cash",
            "fundId": "fund",
            "reason": "Synthetic correction",
        }
        self.actor = Row(id="actor-a")
        self.port = Row(
            payload=lambda: self.payload,
            state=Row(user=self.actor, tenant=Row(settings={"timezone": "UTC"})),
            request=Row(
                headers={"Idempotency-Key": "intent-001"},
                method="POST",
                path="/api/tenants/hotel-a/payments",
            ),
        )
        self.scope.enter_context(use_runtime(self.port))
        self.stay = Row(
            id="booking-a",
            tenant_id="hotel-a",
            status="IN_HOUSE",
            version=1,
            currency="VND",
            base_currency="VND",
            exchange_rate=Decimal(1),
            check_in=date(2026, 11, 1),
            check_out=date(2026, 11, 3),
        )
        self.invoice = Row(
            id="invoice-a",
            tenant_id="hotel-a",
            status="POSTED",
            reservation_id=None,
            total=Decimal("100.0000"),
            currency="VND",
            base_currency="VND",
            exchange_rate=Decimal(1),
        )
        self.fund = Row(id="fund", name="Synthetic fund")
        self.method = Row(id="cash", name="Cash")
        self.bdb = self.scope.enter_context(patch.object(booking, "db"))
        self.fdb = self.scope.enter_context(patch.object(finance, "db"))
        self.scope.enter_context(patch.object(booking, "find_reservation", return_value=self.stay))
        self.scope.enter_context(patch.object(finance, "invoice_row", return_value=self.invoice))
        self.scope.enter_context(
            patch.object(booking, "begin_money", return_value=("intent-001", "digest", None))
        )
        self.scope.enter_context(
            patch.object(finance, "begin", return_value=("intent-001", "digest", None))
        )
        self.scope.enter_context(
            patch.object(booking, "finish_money", return_value={"saved": True})
        )
        self.scope.enter_context(
            patch.object(finance, "finish", side_effect=lambda t, k, f, value: value)
        )
        self.scope.enter_context(
            patch.object(finance, "invoice_json", return_value={"id": self.invoice.id})
        )
        self.scope.enter_context(
            patch.object(booking, "totals", return_value=(Decimal(100), Decimal(0), Decimal(100)))
        )
        self.scope.enter_context(
            patch.object(finance, "payment_totals", return_value=(Decimal(0), Decimal(0)))
        )
        self.scope.enter_context(patch.object(booking, "master", return_value=self.method))
        self.scope.enter_context(patch.object(finance, "master", return_value=self.method))
        self.locks = self.scope.enter_context(
            patch.object(finance, "lock_funds", return_value={"fund": self.fund})
        )
        self.ledger = self.scope.enter_context(patch.object(finance, "ledger"))
        self.scope.enter_context(patch.object(booking, "audit"))
        self.scope.enter_context(patch.object(finance, "audit"))

    def test_booking_overpayment_is_rejected_before_fund_or_ledger_writes(self):
        self.payload["amount"] = "100.0001"
        with self.assertRaises(ApiError) as error:
            booking.handle_add_payment("hotel-a", self.stay.id)
        self.assertEqual(error.exception.code, "overpayment")
        self.bdb.session.add.assert_not_called()
        self.locks.assert_not_called()

    def test_booking_payment_uses_exact_decimal_and_an_equally_signed_ledger_entry(self):
        self.scope.enter_context(
            patch.object(
                booking, "Payment", side_effect=lambda **values: Row(id="payment-a", **values)
            )
        )
        booking.handle_add_payment("hotel-a", self.stay.id)
        payment, entry = [call.args[0] for call in self.bdb.session.add.call_args_list]
        self.assertEqual(payment.amount, Decimal("25.1234"))
        self.assertEqual(entry.amount, payment.amount)
        self.assertEqual(entry.base_amount, payment.base_amount)
        self.assertEqual(entry.tenant_id, "hotel-a")
        self.assertEqual(entry.payment_id, payment.id)
        self.assertEqual(entry.user_id, self.actor.id)

    def test_money_in_another_currency_is_rejected_before_any_write(self):
        def adjust_closed_stay():
            with patch.object(self.stay, "status", "CHECKED_OUT"):
                booking.handle_adjust_closed_stay("hotel-a", self.stay.id)

        handlers = {
            "booking charge": lambda: booking.handle_add_charge("hotel-a", self.stay.id),
            "closed stay adjustment": adjust_closed_stay,
            "booking payment": lambda: booking.handle_add_payment("hotel-a", self.stay.id),
            "booking refund": lambda: booking.handle_refund_payment(
                "hotel-a", self.stay.id, "payment-a"
            ),
            "pos payment": lambda: finance.handle_pay_invoice("hotel-a", self.invoice.id),
            "pos refund": lambda: finance.handle_refund_invoice(
                "hotel-a", self.invoice.id, "payment-a"
            ),
        }
        for name, handler in handlers.items():
            for currency in ("USD", "vnd", "", None, ["VND"]):
                with self.subTest(endpoint=name, currency=currency):
                    self.payload["currency"] = currency
                    with self.assertRaises(ApiError) as error:
                        handler()
                    self.assertEqual(error.exception.status, 409)
                    self.assertEqual(error.exception.code, "currency_mismatch")
        self.bdb.session.add.assert_not_called()
        self.fdb.session.add.assert_not_called()
        self.locks.assert_not_called()
        self.ledger.assert_not_called()

    def test_closed_booking_rejects_money_and_committed_replay_does_not_write(self):
        self.stay.status = "CHECKED_OUT"
        with self.assertRaises(ApiError) as error:
            booking.handle_add_payment("hotel-a", self.stay.id)
        self.assertEqual(error.exception.code, "stay_closed")
        with patch.object(
            booking, "begin_money", return_value=("intent-001", "digest", {"original": True})
        ):
            self.assertEqual(
                booking.handle_add_payment("hotel-a", self.stay.id), ({"original": True}, 201)
            )
        self.bdb.session.add.assert_not_called()

    def test_booking_refund_cannot_exceed_the_remaining_payment(self):
        payment = Row(id="payment-a", amount=Decimal(100))
        self.bdb.session.execute.return_value.scalar_one_or_none.return_value = payment
        self.bdb.session.scalar.return_value = Decimal("80.0000")
        with self.assertRaises(ApiError) as error:
            booking.handle_refund_payment("hotel-a", self.stay.id, payment.id)
        self.assertEqual(error.exception.code, "over_refund")
        self.bdb.session.add.assert_not_called()
        self.locks.assert_not_called()

    def test_final_partial_refund_conserves_the_original_base_amount(self):
        payment = Row(
            id="payment-a",
            tenant_id="hotel-a",
            currency="USD",
            amount=Decimal("3.0000"),
            base_amount=Decimal("10.0000"),
            base_currency="VND",
            exchange_rate=Decimal("3.33333333"),
        )
        for amount, previous, previous_base, expected in [
            ("1", "0", "0", "3.3333"),
            ("1", "1", "3.3333", "3.3334"),
            ("1", "2", "6.6667", "3.3333"),
        ]:
            with self.subTest(previous=previous):
                self.bdb.session.execute.return_value.one.return_value = (
                    Decimal(previous),
                    Decimal(previous_base),
                )
                result = booking.refund_snapshot(payment, Decimal(amount))
                self.assertEqual(result["base_amount"], Decimal(expected))

    def status_setup(self, status):
        self.payload = {"status": status, "expectedVersion": 1}
        room = Row(number="101", condition="clean", active=True)
        linked = Row(room_number="101", room_type_id="type-a", active=True)
        self.scope.enter_context(
            patch.object(booking, "begin_write", return_value=("intent-001", "digest", None))
        )
        self.scope.enter_context(patch.object(booking, "rows_for", return_value=[linked]))
        self.scope.enter_context(patch.object(booking, "lock_rooms", return_value=[room]))
        self.scope.enter_context(patch.object(booking, "lock_inventory"))
        inventory = self.scope.enter_context(patch.object(booking, "inventory"))
        self.scope.enter_context(
            patch.object(booking, "reservation_json", return_value={"id": self.stay.id})
        )
        self.scope.enter_context(
            patch.object(booking, "finish_write", side_effect=lambda t, k, f, value: value)
        )
        return room, linked, inventory

    def test_checkout_with_debt_is_rejected_before_dirty_room_or_inventory_changes(self):
        room, linked, inventory = self.status_setup("CHECKED_OUT")
        with self.assertRaises(ApiError) as error:
            booking.handle_change_status("hotel-a", self.stay.id)
        self.assertEqual(error.exception.code, "unpaid_balance")
        self.assertEqual(room.condition, "clean")
        self.assertTrue(linked.active)
        inventory.assert_not_called()

    def test_paid_checkout_marks_rooms_dirty_and_releases_exact_stay_inventory(self):
        room, linked, inventory = self.status_setup("CHECKED_OUT")
        self.scope.enter_context(
            patch.object(booking, "totals", return_value=(Decimal(100), Decimal(100), Decimal(0)))
        )
        task = self.scope.enter_context(patch.object(booking, "checkout_task"))
        booking.handle_change_status("hotel-a", self.stay.id)
        self.assertEqual(self.stay.status, "CHECKED_OUT")
        self.assertEqual(room.condition, "dirty")
        self.assertFalse(linked.active)
        task.assert_called_once_with(room, self.stay)
        self.assertEqual(inventory.call_args.args[-1], -1)

    def test_checkin_requires_clean_active_rooms_and_a_current_booking_version(self):
        self.stay.status = "CONFIRMED"
        room, _, _ = self.status_setup("IN_HOUSE")
        room.condition = "dirty"
        clock = self.scope.enter_context(patch.object(booking, "datetime"))
        clock.now.return_value = datetime(2026, 11, 1, tzinfo=timezone.utc)
        with self.assertRaises(ApiError) as error:
            booking.handle_change_status("hotel-a", self.stay.id)
        self.assertEqual(error.exception.code, "room_not_ready")
        room.condition = "clean"
        self.payload["expectedVersion"] = 0
        with self.assertRaises(ApiError) as error:
            booking.handle_change_status("hotel-a", self.stay.id)
        self.assertEqual(error.exception.code, "version_required")
        self.payload["expectedVersion"] = 1
        self.stay.version = 2
        with self.assertRaises(ApiError) as error:
            booking.handle_change_status("hotel-a", self.stay.id)
        self.assertEqual(error.exception.code, "stale_booking")

    def test_valid_checkin_invalidates_stale_room_tasks_without_releasing_inventory(self):
        self.stay.status = "CONFIRMED"
        room, linked, inventory = self.status_setup("IN_HOUSE")
        clock = self.scope.enter_context(patch.object(booking, "datetime"))
        clock.now.return_value = datetime(2026, 11, 1, tzinfo=timezone.utc)
        tasks = self.scope.enter_context(patch.object(booking, "invalidate_room_tasks"))
        booking.handle_change_status("hotel-a", self.stay.id)
        self.assertEqual(self.stay.status, "IN_HOUSE")
        self.assertTrue(linked.active)
        tasks.assert_called_once_with(room, "checkin")
        inventory.assert_not_called()

    def test_future_arrival_cannot_be_marked_no_show_or_release_rooms(self):
        self.stay.status = "CONFIRMED"
        _, linked, inventory = self.status_setup("NO_SHOW")
        clock = self.scope.enter_context(patch.object(booking, "datetime"))
        clock.now.return_value = datetime(2026, 10, 31, tzinfo=timezone.utc)
        with self.assertRaises(ApiError) as error:
            booking.handle_change_status("hotel-a", self.stay.id)
        self.assertEqual(error.exception.code, "arrival_not_due")
        self.assertTrue(linked.active)
        inventory.assert_not_called()

    def test_cancellation_releases_the_reserved_stay_and_preserves_its_identity(self):
        self.stay.status = "CONFIRMED"
        _, linked, inventory = self.status_setup("CANCELLED")
        booking.handle_change_status("hotel-a", self.stay.id)
        self.assertEqual(self.stay.status, "CANCELLED")
        self.assertEqual(self.stay.id, "booking-a")
        self.assertFalse(linked.active)
        inventory.assert_called_once_with(
            "hotel-a", [linked], date(2026, 11, 1), date(2026, 11, 3), -1
        )

    def test_pos_overpayment_and_unposted_invoice_never_write_a_ledger(self):
        self.payload["amount"] = "100.0001"
        with self.assertRaises(ApiError) as error:
            finance.handle_pay_invoice("hotel-a", self.invoice.id)
        self.assertEqual(error.exception.code, "overpayment")
        self.invoice.status = "DRAFT"
        with self.assertRaises(ApiError) as error:
            finance.handle_pay_invoice("hotel-a", self.invoice.id)
        self.assertEqual(error.exception.code, "invoice_closed")
        self.fdb.session.add.assert_not_called()
        self.ledger.assert_not_called()

    def test_pos_payment_preserves_four_decimals_and_reuses_the_frozen_fx_snapshot(self):
        self.invoice.base_currency, self.invoice.exchange_rate = "USD", Decimal("0.50000000")
        self.scope.enter_context(
            patch.object(
                finance, "PosPayment", side_effect=lambda **values: Row(id="pos-payment", **values)
            )
        )
        result = finance.handle_pay_invoice("hotel-a", self.invoice.id)
        payment = self.fdb.session.add.call_args.args[0]
        self.assertEqual(payment.amount, Decimal("25.1234"))
        self.assertEqual(payment.base_amount, Decimal("12.5617"))
        self.assertEqual(result, {"id": self.invoice.id})
        self.assertEqual(self.ledger.call_args.args[3:5], (Decimal("25.1234"), "pos_payment"))
        self.assertIs(self.ledger.call_args.kwargs["source"], payment)

    def test_pos_final_refund_uses_remaining_base_and_negative_ledger_amount(self):
        payment = Row(
            id="pos-payment",
            amount=Decimal(3),
            fund_id="fund",
            base_amount=Decimal(10),
            base_currency="VND",
            exchange_rate=Decimal("3.33333333"),
        )
        self.fdb.session.scalar.side_effect = [Decimal(2), Decimal("6.6667")]
        self.scope.enter_context(patch.object(finance, "ensure_available"))
        self.scope.enter_context(
            patch.object(
                finance, "PosRefund", side_effect=lambda **values: Row(id="pos-refund", **values)
            )
        )
        refund = finance.refund_pos(self.invoice, payment, Decimal(1), "Confirmed correction")
        self.assertEqual(refund.base_amount, Decimal("3.3333"))
        self.assertEqual(self.ledger.call_args.args[3:5], (Decimal(-1), "pos_refund"))
        self.assertEqual(self.ledger.call_args.kwargs["base_amount"], Decimal("-3.3333"))

    def test_pos_line_values_are_independently_computed_with_decimal_precision(self):
        service = Row(id="service", name="Synthetic service", data={"price": "10.1234"})
        with patch.object(finance, "master", return_value=service):
            items = finance.invoice_items("hotel-a", [{"serviceId": "service", "quantity": "2"}])
        self.assertEqual(items[0]["amount"], "20.2468")
        self.assertEqual(items[0]["unitPrice"], "10.1234")

    def test_booking_linked_pos_cannot_cancel_an_amount_already_paid_by_the_guest(self):
        self.invoice.reservation_id = self.stay.id
        self.scope.enter_context(patch.object(finance, "find_reservation", return_value=self.stay))
        self.scope.enter_context(
            patch.object(finance, "totals", return_value=(Decimal(100), Decimal(80), Decimal(20)))
        )
        with self.assertRaises(ApiError) as error:
            finance.handle_cancel_invoice("hotel-a", self.invoice.id)
        self.assertEqual(error.exception.code, "refund_required")
        self.fdb.session.add.assert_not_called()
        self.ledger.assert_not_called()

    def test_draft_pos_cancellation_restores_stock_without_fabricating_a_refund(self):
        from pms_api.inventory import application as inventory

        self.invoice.status = "DRAFT"
        with (
            patch.object(inventory, "cancel_pos_stock") as restore,
            patch.object(finance, "refund_pos") as refund,
        ):
            finance.handle_cancel_invoice("hotel-a", self.invoice.id)
        self.assertEqual(self.invoice.status, "CANCELLED")
        restore.assert_called_once_with(self.invoice, self.payload["reason"])
        refund.assert_not_called()


class IntentReplayUnitTests(unittest.TestCase):
    def test_same_actor_method_path_and_payload_replay_but_any_changed_identity_conflicts(self):
        context = Row(
            request=Row(
                headers={"Idempotency-Key": "stable-intent-001"},
                path="/api/tenants/a/bookings",
                method="POST",
            ),
            state=Row(user=Row(id="actor-a")),
        )
        database = Mock()
        lookup = database.session.execute.return_value.scalar_one_or_none
        lookup.return_value = None
        with use_runtime(context), patch.object(booking, "db", database):
            key, digest, old = booking.begin_write("hotel-a", {"amount": "10.0000"})
            self.assertIsNone(old)
            lookup.return_value = Row(fingerprint=digest, response={"id": "original-record"})
            self.assertEqual(
                booking.begin_write("hotel-a", {"amount": "10.0000"})[2], {"id": "original-record"}
            )
            for change in ("body", "method", "actor", "path"):
                with self.subTest(change=change):
                    context.request.method, context.request.path, context.state.user.id = (
                        "POST",
                        "/api/tenants/a/bookings",
                        "actor-a",
                    )
                    data = {"amount": "10.0000"}
                    if change == "body":
                        data["amount"] = "10.0001"
                    if change == "method":
                        context.request.method = "PUT"
                    if change == "actor":
                        context.state.user.id = "actor-b"
                    if change == "path":
                        context.request.path = "/api/tenants/a/refunds"
                    with self.assertRaises(ApiError) as error:
                        booking.begin_write("hotel-a", data)
                    self.assertEqual(error.exception.code, "idempotency_conflict")
            database.session.add.assert_not_called()
