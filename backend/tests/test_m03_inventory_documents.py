from datetime import UTC, date, datetime
from decimal import Decimal as D
from types import SimpleNamespace as Row

from pms_api.inventory import application as stock
from tests.application_fixture import ApplicationCase


class DocumentTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.day = date(2026, 1, 3)
        self.stub(stock, "local_date", return_value=self.day)
        self.stub(stock, "tenant_currency", return_value="VND")
        self.control = Row(last_date=None, opening_locked=False)
        self.stub(stock, "control", return_value=self.control)
        self.begin = self.stub(stock, "begin", return_value=("key", "hash", None))
        self.stub(stock, "finish", side_effect=lambda tenant, key, fp, body: body)
        self.audit = self.stub(stock, "audit")
        self.masters = {
            "a": Row(id="a", name="Bar"),
            "b": Row(id="b", name="Kitchen"),
            "tea": Row(id="tea", name="Tea", data={"costPrice": "3", "minStock": "5"}),
        }
        self.stub(stock, "scoped_master", side_effect=lambda tenant, kind, key: self.masters[key])
        self.balances = {
            (key, "tea"): Row(
                warehouse_id=key, item_id="tea", quantity=D(q), cost_value=D(3 * q), version=2
            )
            for key, q in (("a", 10), ("b", 0))
        }
        self.source = self.balances["a", "tea"]
        self.lock = self.stub(stock, "lock_balances", return_value=self.balances)
        self.movements = []
        self.session = self.stub(stock, "db").session

        def save(row):
            row.id = "doc"
            row.created_at = datetime(2026, 1, 3, tzinfo=UTC)
            if isinstance(row, stock.StockMovement):
                self.movements.append(row)

        self.session.add.side_effect = save
        self.session.scalar.return_value = None
        self.session.scalars.return_value = self.movements
        self.data.update(kind="issue", warehouseId="a", lines=[{"itemId": "tea", "quantity": "4"}])

    def test_transfer_conserves_total_quantity_and_cost(self):
        self.data.update(kind="transfer", toWarehouseId="b")
        body = stock.handle_create_document("hotel")
        self.lock.assert_called_once_with("hotel", [("a", "tea"), ("b", "tea")])
        self.assertEqual(
            [(D(r["quantity"]), D(r["costValue"])) for r in body["lines"]], [(-4, -12), (4, 12)]
        )
        self.assertEqual(
            [(r.quantity, r.cost_value, r.version) for r in self.balances.values()],
            [(6, 18, 3), (4, 12, 3)],
        )
        self.assertTrue(all(m.tenant_id == "hotel" for m in self.movements))
        self.assertEqual(body["toWarehouse"], "Kitchen")

    def test_opening_then_count_to_zero_removes_entire_cost(self):
        self.data.update(kind="opening", warehouseId="b")
        body = stock.handle_create_document("hotel")
        self.assertFalse(body["canReverse"])
        self.assertEqual(D(body["lines"][0]["costValue"]), 12)
        self.assert_error(409, "opening_locked", stock.handle_create_document, "hotel")
        self.movements.clear()
        self.data.update(kind="count", lines=[dict(itemId="tea", quantity="0", expectedVersion=3)])
        body = stock.handle_create_document("hotel")
        self.assertEqual(D(body["lines"][0]["costValue"]), -12)
        self.assertEqual(self.balances["b", "tea"].cost_value, 0)

    def test_count_requires_loaded_version_and_rejects_stale_values(self):
        self.data["kind"] = "count"
        for version, status, code in [(True, 422, "version_required"), (1, 409, "stale_stock")]:
            self.data["lines"][0]["expectedVersion"] = version
            self.assert_error(status, code, stock.handle_create_document, "hotel")
        self.assertEqual(self.source.quantity, 10)
        self.assertFalse(self.movements)

    def test_rejects_duplicate_items_and_client_issue_cost(self):
        line = self.data["lines"][0]
        for lines, code in [
            ([line, line], "duplicate_item"),
            ([dict(line, unitCost="1")], "invalid_cost"),
            ([], "invalid_lines"),
        ]:
            self.data["lines"] = lines
            self.assert_error(422, code, stock.handle_create_document, "hotel")
        self.lock.assert_not_called()

    def test_invalid_destination_and_overdraft_leave_stock_unchanged(self):
        self.data.update(kind="transfer", toWarehouseId="a")
        self.assert_error(422, "same_warehouse", stock.handle_create_document, "hotel")
        self.data["toWarehouseId"] = "b"
        self.data["lines"][0]["quantity"] = "11"
        self.assert_error(409, "insufficient_stock", stock.handle_create_document, "hotel")
        self.assertFalse(self.movements)
        self.audit.assert_not_called()

    def test_replay_returns_original_document_without_locking(self):
        self.begin.return_value = ("key", "hash", {"id": "prior"})
        self.assertEqual(stock.handle_create_document("hotel"), ({"id": "prior"}, 201))
        self.lock.assert_not_called()
        self.session.add.assert_not_called()

    def test_period_valuation_excludes_later_receipt_but_reconciles_live_balance(self):
        def entry(q, day):
            return Row(warehouse_id="a", item_id="tea", quantity=D(q), cost_value=D(3 * q)), date(
                2026, 1, day
            )

        self.session.execute.return_value = [entry(5, 1), entry(2, 2), entry(-4, 2), entry(7, 3)]
        self.session.scalars.side_effect = [[self.source], self.masters.values()] * 2

        def report():
            return stock.stock_report("hotel", "a", date(2026, 1, 2), date(2026, 1, 2))

        body = report()
        row = body["rows"][0]
        self.assertEqual(
            [
                D(row[k])
                for k in ("openingQuantity", "received", "issued", "closingQuantity", "quantity")
            ],
            [5, 2, 4, 3, 10],
        )
        self.assertTrue(row["lowStock"])
        self.assertEqual(D(body["summary"]["valuation"]), 9)
        self.assertTrue(body["summary"]["reconciled"])
        self.source.cost_value += 1
        self.assertFalse(report()["summary"]["reconciled"])
