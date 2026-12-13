"""M04 acceptance sample sizes, on the dedicated PostgreSQL test database only."""

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select, text

from pms_api.bookings.models import LedgerEntry, Payment, Refund, Reservation
from pms_api.extensions import db
from pms_api.security import set_context
from tests.domain_fixture import DomainTestCase


class ConsistencyAcceptanceTests(DomainTestCase):
    def save_report(self, name, report):
        directory = Path(
            os.environ.get(
                "PMS_ACCEPTANCE_REPORT_DIR",
                Path(__file__).resolve().parents[1] / ".test-results" / "acceptance",
            )
        )
        directory.mkdir(parents=True, exist_ok=True)
        (directory / (name + ".json")).write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )

    def data(self, index):
        start = date.today() + timedelta(days=2 * index)
        return {
            "guest": "Synthetic acceptance guest",
            "room": "101",
            "sourceId": "direct-a",
            "checkIn": str(start),
            "checkOut": str(start + timedelta(days=1)),
        }

    def test_fifty_room_night_races_have_one_winner_each(self):
        report = {
            "metric": "M04",
            "plannedTrials": 50,
            "requestsPerTrial": 2,
            "trials": [],
            "status": "running",
        }
        self.save_report("M04-room-races", report)
        clients = [self.login(), self.login()]
        winners = set()
        started = time.perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                for index in range(50):
                    barrier = threading.Barrier(2)
                    body = self.data(index)

                    def create(actor):
                        client, headers = clients[actor]
                        barrier.wait(timeout=15)
                        return self.request(
                            "POST",
                            "/reservations",
                            body,
                            client=client,
                            headers=headers,
                            key=f"accept-race-{index:02d}-{actor}",
                        )

                    results = list(pool.map(create, range(2)))
                    statuses = sorted(r.status_code for r in results)
                    report["trials"].append({"trial": index + 1, "statuses": statuses})
                    self.assertEqual(statuses, [201, 409], [r.json for r in results])
                    winners.add(next(r.json["id"] for r in results if r.status_code == 201))
            with self.app.app_context():
                set_context(self.owner_id, self.tenant_id)
                overlaps = db.session.execute(
                    text(
                        "SELECT count(*) FROM reservation_rooms a JOIN reservation_rooms b ON a.tenant_id=b.tenant_id AND a.room_id=b.room_id AND a.id<b.id AND a.active AND b.active AND a.check_in<b.check_out AND b.check_in<a.check_out"
                    )
                ).scalar_one()
                count = db.session.scalar(
                    select(func.count())
                    .select_from(Reservation)
                    .where(Reservation.tenant_id == self.tenant_id)
                )
                self.assertEqual(overlaps, 0)
                self.assertEqual(count, 50)
                db.session.rollback()
            self.assertEqual(len(winners), 50)
            report.update(
                status="passed",
                activeRoomNightOverlaps=0,
                committedBookings=count,
                seconds=round(time.perf_counter() - started, 3),
            )
        except Exception:
            report["status"] = "failed"
            raise
        finally:
            self.save_report("M04-room-races", report)

    def test_fifty_retried_business_operations_do_not_duplicate_records_or_money(self):
        report = {
            "metric": "M04",
            "planned": {"booking": 20, "payment": 15, "refund": 15},
            "repeatsAfterFirst": 2,
            "operations": [],
            "status": "running",
        }
        self.save_report("M04-retries", report)

        def repeated(kind, index, path, body):
            key = f"accept-retry-{kind}-{index:02d}"
            results = [self.request("POST", path, body, key=key) for _ in range(3)]
            report["operations"].append(
                {"kind": kind, "case": index + 1, "statuses": [r.status_code for r in results]}
            )
            for response in results:
                self.assertEqual(response.status_code, 201, response.json)
                self.assertEqual(response.json, results[0].json)
            return results[0].json

        try:
            bookings = [repeated("booking", i, "/reservations", self.data(i)) for i in range(20)]
            for index, booking in enumerate(bookings[:15]):
                paid = repeated(
                    "payment",
                    index,
                    f"/reservations/{booking['id']}/payments",
                    {"amount": "20", "methodId": "cash-a", "fundId": "fund-a"},
                )
                payment_id = paid["payments"][0]["id"]
                repeated(
                    "refund",
                    index,
                    f"/reservations/{booking['id']}/payments/{payment_id}/refund",
                    {"amount": "5", "reason": "Synthetic acceptance refund"},
                )
            changed = self.request(
                "POST",
                "/reservations",
                {**self.data(0), "guest": "Different synthetic payload"},
                key="accept-retry-booking-00",
            )
            self.assertEqual(changed.status_code, 409)
            with self.app.app_context():
                set_context(self.owner_id, self.tenant_id)
                counts = {
                    model.__tablename__: db.session.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(model.tenant_id == self.tenant_id)
                    )
                    for model in (Reservation, Payment, Refund, LedgerEntry)
                }
                total = db.session.scalar(
                    select(func.sum(LedgerEntry.amount)).where(
                        LedgerEntry.tenant_id == self.tenant_id
                    )
                )
                self.assertEqual(
                    counts,
                    {"reservations": 20, "payments": 15, "refunds": 15, "ledger_entries": 30},
                )
                self.assertEqual(total, Decimal("225"))
                db.session.rollback()
            self.assertEqual(len(report["operations"]), 50)
            report.update(
                status="passed",
                finalCounts=counts,
                ledgerNet=str(total),
                changedPayloadStatus=changed.status_code,
            )
        except Exception:
            report["status"] = "failed"
            raise
        finally:
            self.save_report("M04-retries", report)
