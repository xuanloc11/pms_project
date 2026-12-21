from datetime import UTC, date, datetime
from decimal import Decimal as D
from types import SimpleNamespace as Row
from unittest.mock import Mock

from pms_api.reports import application as reports
from pms_api.saas_billing import application as billing
from tests.application_fixture import ApplicationCase


class InvoiceTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.session = self.stub(billing, "db").session
        self.invoice = billing.SaaSInvoice(
            id="inv", number=17, amount=D("100"), tenant_id="hotel", currency="USD"
        )
        self.session.scalar.return_value = self.invoice
        self.session.get.return_value = Row(name="Hotel")
        self.payments = []
        self.refunds = []
        self.session.scalars.return_value.all.side_effect = lambda: next(self.responses)
        self.responses = iter([self.payments, self.refunds] * 4)
        self.stub(billing, "begin_money", return_value=("key", "hash", None))
        self.stub(
            billing,
            "finish_write",
            side_effect=lambda tenant, key, fp, result, **kw: (result, kw["status"]),
        )
        self.audit = self.stub(billing, "audit")

        def save(row):
            row.id = "txn"
            (self.payments if isinstance(row, billing.SaaSPayment) else self.refunds).append(row)

        self.session.add.side_effect = save

    def test_payment_then_partial_refund_reopens_balance(self):
        self.data.update(amount="100", method="bank")
        body, status = billing.handle_add_payment("inv")
        self.assertEqual((status, body["status"], D(body["balance"])), (201, "paid", 0))
        self.assertEqual(self.payments[0].tenant_id, "hotel")
        self.data = {"amount": "12.25", "reason": "correction"}
        self.session.scalar.side_effect = [self.invoice, self.invoice, self.payments[0], D(0)]
        body, status = billing.handle_refund_payment("inv", "txn")
        self.assertEqual((status, body["status"], D(body["balance"])), (201, "partial", D("12.25")))
        self.assertEqual(D(body["payments"][0]["refundable"]), D("87.75"))
        self.assertEqual(self.refunds[0].invoice_id, "inv")
        self.assertEqual(self.audit.call_args.args[0], "saas.payment_refunded")

    def test_refund_limit_accounts_for_previous_refunds(self):
        self.data.update(amount="10.01", reason="duplicate")
        self.session.scalar.side_effect = [
            self.invoice,
            self.invoice,
            Row(id="p", amount=D(25)),
            D(15),
        ]
        self.assert_error(409, "refund_exceeds_payment", billing.handle_refund_payment, "inv", "p")
        self.session.add.assert_not_called()

    def test_void_stops_new_payments(self):
        self.data.update(reason="duplicate")
        self.assertEqual(billing.handle_void_invoice("inv")["status"], "void")
        self.data = {"amount": "1", "method": "cash"}
        self.assert_error(409, "invoice_void", billing.handle_add_payment, "inv")
        self.session.add.assert_not_called()

    def test_invalid_or_excess_payment_never_writes(self):
        self.data.update(amount="101", method="wire")
        self.assert_error(422, "invalid_method", billing.handle_add_payment, "inv")
        self.data["method"] = "cash"
        self.assert_error(409, "overpayment", billing.handle_add_payment, "inv")
        self.session.add.assert_not_called()
        self.audit.assert_not_called()


class ReportTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.session = self.stub(reports, "db").session
        self.first = date(2026, 1, 1)
        self.second = date(2026, 1, 2)
        self.end = date(2026, 1, 3)
        self.port.date_range = lambda: ("2026-01-01", "2026-01-03")
        self.stub(reports, "utcnow", return_value=datetime(2026, 1, 2, 12, tzinfo=UTC))

    def test_daily_rollforward_separates_forecast_revenue_and_cash(self):
        self.stub(
            reports,
            "nightly_groups",
            return_value=[
                (self.first, "CHECKED_OUT", D(120), 2),
                (self.first, "CONFIRMED", D(40), 1),
                (self.second, "IN_HOUSE", D(60), 1),
            ],
        )
        self.session.scalar.return_value = D(10)
        self.session.execute.side_effect = [
            [(self.first, D(110))],
            [
                (self.first, "payment", 100, 100, 0),
                (self.second, "refund", -15, 0, 15),
                (self.second, "expense", -5, 0, 5),
            ],
        ]
        sale = Row(
            posted_at=datetime(2026, 1, 1, tzinfo=UTC),
            cancelled_at=datetime(2026, 1, 2, tzinfo=UTC),
            total=D(50),
        )
        self.session.scalars.side_effect = [[], [], [sale], [], []]
        body = reports.handle_financial_report("hotel")
        first, second = body["rows"]
        self.assertEqual(D(first["closing"]), D(second["opening"]))
        self.assertEqual([D(x["realizedRevenue"]) for x in body["rows"]], [50, -50])
        for field, expected in dict(
            opening=10,
            closing=90,
            netCash=80,
            netReceipts=85,
            recognizedRevenue=110,
            roomRevenue=120,
            forecastRoomRevenue=220,
            adr=60,
            servedNights=2,
        ).items():
            self.assertEqual(D(body["summary"][field]), expected, field)

    def test_base_currency_debt_includes_retail_and_net_booking_payments(self):
        self.session.scalar.return_value = 0
        self.session.scalars.side_effect = [
            [],
            [],
            [],
            [Row(id="b", status="CONFIRMED")],
            [Row(id="s", base_amount=D(40))],
        ]

        def grouped(key, amount):
            return Mock(all=Mock(return_value=[(key, D(amount))]))

        self.session.execute.side_effect = [
            Mock(all=Mock(return_value=[])),
            [],
            [],
            grouped("b", 100),
            grouped("b", 5),
            grouped("b", 30),
            grouped("b", 10),
            grouped("s", 35),
            grouped("s", 2),
        ]
        body = reports.financial_data("hotel", self.first, self.end, "VND", basis="base")
        self.assertEqual(D(body["snapshot"]["deposits"]), 20)
        self.assertEqual(D(body["snapshot"]["debt"]), 92)
        self.assertEqual(D(body["summary"]["adr"]), 0)

    def test_revenue_includes_empty_days_and_distinct_rooms(self):
        self.session.execute.side_effect = [
            Mock(all=Mock(return_value=[(self.first, "CONFIRMED", D(75), 2)])),
            Mock(all=Mock(return_value=[(self.first, 1)])),
        ]
        rows = reports.handle_revenue_report("hotel")["rows"]
        self.assertEqual(
            [(D(r["amount"]), r["nights"], r["reservedRooms"]) for r in rows],
            [(75, 2, 1), (0, 0, 0)],
        )

    def test_unknown_currency_or_basis_rejected_before_query(self):
        for field in ("currency", "basis"):
            self.port.request.args = {field: "invalid"}
            self.assert_error(422, "invalid_" + field, reports.handle_revenue_report, "hotel")
        self.session.execute.assert_not_called()
