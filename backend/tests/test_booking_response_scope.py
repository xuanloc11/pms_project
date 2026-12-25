"""A single booking response must not read the hotel's whole guest book."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import event

from pms_api.core_models import utcnow
from pms_api.extensions import db
from tests.domain_fixture import DomainTestCase


class BookingResponseScopeTests(DomainTestCase):
    def test_single_booking_responses_load_only_their_own_guests(self):
        start = utcnow().astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        stay = {
            "sourceId": "direct-a",
            "checkIn": str(start),
            "checkOut": str(start + timedelta(days=1)),
        }
        other = self.request(
            "post", "/reservations", json={**stay, "guest": "Other guest", "room": "102"}
        )
        self.assertEqual(other.status_code, 201, other.json)
        loaded = []

        def record(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().startswith("SELECT") and "FROM guests" in statement:
                loaded.append(cursor.rowcount)

        with self.app.app_context():
            engine = db.engine
        event.listen(engine, "after_cursor_execute", record)
        try:
            created = self.request(
                "post", "/reservations", json={**stay, "guest": "Own guest", "room": "101"}
            )
            self.assertEqual(created.status_code, 201, created.json)
            detail = self.request("get", f"/reservations/{created.json['id']}")
        finally:
            event.remove(engine, "after_cursor_execute", record)

        for response in (created, detail):
            self.assertEqual([g["name"] for g in response.json["guests"]], ["Own guest"])
        self.assertTrue(loaded)
        self.assertLessEqual(max(loaded), 1, loaded)
