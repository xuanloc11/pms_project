"""Synthetic only. No participant evidence."""

import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.score_uat import QUESTIONS, TASKS, score, sus


class SyntheticUat(unittest.TestCase):
    def test_sus(self):
        for pair, value in [([1, 5], 0), ([3, 3], 50), ([5, 1], 100)]:
            self.assertEqual(sus(pair * 5), value)
        with self.assertRaises(ValueError):
            sus([0] * 10)

    def fixture(self, n=5, confirm="true", notes="synthetic", seconds=900, low=False):
        with TemporaryDirectory() as folder:
            a, b = Path(folder) / "tasks", Path(folder) / "responses"
            with a.open("w", newline="") as ta, b.open("w", newline="") as tb:
                t, s = csv.writer(ta), csv.writer(tb)
                header = ["participant", "outsideTeamConfirmed"]
                t.writerow([*header, "role", "task", "success", "elapsedSeconds", "notes"])
                s.writerow([*header, *QUESTIONS])
                for i in range(n):
                    s.writerow([i, confirm, *([3, 3] if low else [5, 1]) * 5])
                    for task in TASKS:
                        t.writerow([i, confirm, "HOTEL_OWNER", task, i != 0, seconds, notes])
            return score(a, b)

    def test_thresholds(self):
        result = self.fixture()
        self.assertEqual(result["completionPercent"], 80)
        self.assertTrue(result["U01"])
        self.assertTrue(result["B04Timing"])
        self.assertFalse(self.fixture(seconds=901)["B04Timing"])
        self.assertFalse(self.fixture(low=True)["U01"])

    def test_incomplete(self):
        for kwargs in [dict(n=4), dict(confirm=""), dict(confirm="false"), dict(notes="")]:
            with self.assertRaises(ValueError):
                self.fixture(**kwargs)
