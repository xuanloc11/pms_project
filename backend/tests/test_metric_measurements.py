"""Metric history must preserve denominators, sources and unverified status."""

import copy
import unittest
from datetime import UTC, datetime

from common import ApiError
from pms_api.admin.metrics_domain import CATALOG, validated


class MetricMeasurementTests(unittest.TestCase):
    def body(self):
        return {
            "runId": "run-1",
            "metricCode": "M04",
            "environment": "local_windows",
            "status": "passed",
            "measuredAt": datetime.now(UTC).isoformat(),
            "value": 100,
            "unit": "percent",
            "total": 50,
            "passed": 50,
            "failed": 0,
            "skipped": 0,
            "evidence": {
                "kind": "integration",
                "sha256": "a" * 64,
                "note": "50 measured cases",
                "limitations": [],
            },
        }

    def test_catalog_retains_exact_twenty_two_commitment_codes(self):
        self.assertEqual(len(CATALOG), 22)
        self.assertEqual(
            set(CATALOG),
            {f"M{i:02d}" for i in range(1, 9)}
            | {f"A{i:02d}" for i in range(1, 7)}
            | {f"B{i:02d}" for i in range(1, 5)}
            | {f"U{i:02d}" for i in range(1, 5)},
        )

    def test_valid_measurement_preserves_evidence_and_counts(self):
        original = self.body()
        value = validated(original)
        self.assertEqual(value["total"], 50)
        self.assertEqual(value["passed"], 50)
        self.assertEqual(value["evidence"], original["evidence"])

    def test_invalid_denominators_units_values_and_secret_payloads_are_rejected(self):
        changes = [
            {"total": 49},
            {"passed": True},
            {"unit": "ms"},
            {"value": float("nan")},
            {"value": float("inf")},
            {"value": 101},
            {"metricCode": "A99"},
            {"measuredAt": "2026-12-13T00:00:00"},
            {"apiKey": "extra-secret"},
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ApiError):
                validated({**self.body(), **change})
        body = self.body()
        body["evidence"]["note"] = "Bearer secret-test-token"
        with self.assertRaises(ApiError):
            validated(body)

    def test_unverified_has_no_fake_numeric_value_and_partial_is_not_passed(self):
        body = self.body()
        body.update(status="not_verified", value=None, total=0, passed=0)
        self.assertIsNone(validated(body)["value"])
        body = self.body()
        body["evidence"]["limitations"] = ["Human review pending"]
        with self.assertRaises(ApiError):
            validated(body)
        body["status"] = "partial"
        self.assertEqual(validated(body)["status"], "partial")

    def test_validation_never_mutates_callers_data(self):
        body = self.body()
        original = copy.deepcopy(body)
        validated(body)
        self.assertEqual(body, original)
