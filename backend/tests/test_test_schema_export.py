"""Offline schema export must contain real migration/RLS DDL and never connect."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.export_test_schema import export


class TestSchemaExportTests(unittest.TestCase):
    def test_export_contains_current_core_ai_tables_and_security_without_database_io(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("sqlalchemy.engine.Engine.connect", side_effect=AssertionError("database IO")),
        ):
            result = export(directory)
            root = Path(directory)
            core = (root / "01-core.sql").read_text(encoding="utf-8")
            ai = (root / "02-ai-extensions.sql").read_text(encoding="utf-8")
            manifest = json.loads((root / "manifest.json").read_text())
        self.assertEqual(result["heads"], ["0050_metrics_marketing_ai"])
        for name in ("reservations", "daily_plan_rates", "room_rate_plans", "channel_connections"):
            self.assertIn("CREATE TABLE " + name, core)
        for name in ("chatbot_requests", "marketing_generation_jobs", "marketing_publications"):
            self.assertIn("CREATE TABLE " + name, ai)
        self.assertIn("FORCE ROW LEVEL SECURITY", ai)
        self.assertIn("CREATE POLICY chatbot_actor", ai)
        self.assertIn("CREATE TRIGGER marketing_immutable", ai)
        self.assertIn("REVOKE ALL ON marketing_schema_versions FROM pms_test_app", ai)
        self.assertIn("EXCLUDE USING gist", core)
        self.assertIn("DROP CONSTRAINT ck_feature_controls_known_code", core)
        self.assertNotIn("ck_feature_controls_ck_feature_controls", core)
        self.assertIn("'AI_MARKETING_PAGES'", core)
        self.assertFalse(manifest["databaseIO"])
        self.assertIn("current_database() !~ '^pms_test_'", core)

    def test_arbitrary_runtime_identifiers_are_rejected(self):
        for role in ("postgres", "pms_test_app;DROP TABLE users", 'pms_test_"'):
            with (
                self.subTest(role=role),
                tempfile.TemporaryDirectory() as directory,
                self.assertRaises(ValueError),
            ):
                export(directory, role)
