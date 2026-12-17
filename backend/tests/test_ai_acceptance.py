import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask

from common import ApiError
from pms_api.admin.metrics_application import handle_measurements
from pms_api.ai import acceptance


class AcceptanceTests(unittest.TestCase):
    def test_only_super_admin_can_export(self):
        context = SimpleNamespace(
            request=SimpleNamespace(method="GET", args={"evidence": "ai-live-v1"}),
            state=SimpleNamespace(user=SimpleNamespace(global_role="SYSTEM_MANAGER")),
        )
        with (
            patch("pms_api.admin.metrics_application.runtime", return_value=context),
            patch.object(acceptance, "read_evidence") as read,
            self.assertRaises(ApiError) as denial,
        ):
            handle_measurements()
        self.assertEqual(denial.exception.status, 403)
        read.assert_not_called()

    def test_frozen_coverage_and_no_duplicate_invocation(self):
        data = acceptance.dataset()

        def local(case, **kwargs):
            return {"id": case["id"], "attempted": False, "error": None}

        configs = {
            k: {"model": "local", "key": "never-serialized"} for k in ("chatbot", "marketing")
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(acceptance, "ROOT", Path(tmp) / "batch"),
            patch.object(acceptance, "OUTPUT", Path(tmp) / "batch" / "evidence.json"),
            patch("builtins.print"),
            patch.object(acceptance, "PACE", 0),
        ):
            app = Flask(__name__)
            acceptance.execute(app, configs, data, local)
            report = acceptance.json.loads(acceptance.OUTPUT.read_text(encoding="utf8"))
            self.assertEqual(report["status"], "complete")
            rows = report["results"]
            self.assertEqual(len(rows), 270)
            self.assertEqual(len({(row["round"], row["id"]) for row in rows}), 270)
            self.assertNotIn("never-serialized", str(report))
            with self.assertRaises(FileExistsError):
                acceptance.execute(app, configs, data, local)
