"""Safety and business coverage for the fictional local dataset generator."""

import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.engine import make_url

from scripts import seed_chatbot_demo as demo


class ChatbotDemoTests(unittest.TestCase):
    def test_only_the_managed_development_database_can_be_seeded(self):
        for env, host, port, database in (
            ("production", "127.0.0.1", 15432, "pms_local"),
            ("development", "example.invalid", 15432, "pms_local"),
            ("development", "127.0.0.1", 5432, "pms_local"),
            ("development", "127.0.0.1", 15432, "pms_production"),
        ):
            with self.subTest(env=env, host=host, port=port, database=database):
                app = SimpleNamespace(
                    config={
                        "APP_ENV": env,
                        "SQLALCHEMY_DATABASE_URI": make_url(
                            f"postgresql://{host}:{port}/{database}"
                        ),
                    }
                )
                with (
                    patch.object(demo, "credentials", return_value={"port": 15432}),
                    patch.object(demo, "connect") as connect,
                ):
                    with self.assertRaises(demo.SetupError):
                        demo.local_target(app)
                    connect.assert_not_called()

    def test_stays_do_not_overlap_and_cover_real_business_questions(self):
        for today in (date(2026, 12, 21), date(2027, 1, 1), date(2028, 3, 1)):
            for room_count, secondary in ((24, False), (12, True)):
                with self.subTest(today=today, rooms=room_count):
                    rows = demo.scenarios(today, room_count, secondary=secondary)
                    self.assertEqual(
                        {row["status"] for row in rows},
                        {"CONFIRMED", "IN_HOUSE", "CHECKED_OUT", "CANCELLED", "NO_SHOW"},
                    )
                    occupied = set()
                    for row in rows:
                        self.assertLess(row["start"], row["end"])
                        if row["status"] in {"CANCELLED", "NO_SHOW"}:
                            continue
                        for offset in range((row["end"] - row["start"]).days):
                            slot = (row["room"], row["start"] + timedelta(days=offset))
                            self.assertNotIn(slot, occupied)
                            occupied.add(slot)
                        if row["status"] == "CHECKED_OUT":
                            self.assertLessEqual(row["end"], today)
                    self.assertTrue(any(r["refund"] for r in rows))
                    self.assertTrue(any(r["paid"] == "none" for r in rows))
                    for status, field, day in (
                        ("IN_HOUSE", "end", today),
                        ("CONFIRMED", "start", today),
                        ("CONFIRMED", "start", today + timedelta(days=1)),
                    ):
                        self.assertTrue(
                            any(r["status"] == status and r[field] == day for r in rows)
                        )


if __name__ == "__main__":
    unittest.main()
