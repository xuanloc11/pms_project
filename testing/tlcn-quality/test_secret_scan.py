"""Behavior tests use constructed synthetic canaries, never real credentials."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from secret_scan import safe_file, scan_repository, scan_text


class DetectionTests(unittest.TestCase):
    def test_supported_credential_classes_are_detected(self):
        samples = {
            "private-key-header": "-----BEGIN " + "PRIVATE KEY-----",
            "openai-key": "sk-" + "proj-" + "A" * 40,
            "github-token": "ghp" + "_" + "B" * 36,
            "aws-access-id": "AK" + "IA" + "C" * 16,
            "credential-in-url": "postgresql://qa:" + "D" * 20 + "@localhost/test",
            "literal-assigned-secret": "SECRET" + '_KEY="' + "E" * 20 + '"',
        }
        for rule, value in samples.items():
            with self.subTest(rule=rule):
                self.assertIn(rule, {x["rule"] for x in scan_text(value, "sample.txt")})

    def test_report_has_location_and_fingerprint_but_no_value(self):
        secret = "sk-" + "F" * 40
        found = scan_text("first line\n" + secret, "sample.py")
        self.assertEqual(found[0]["line"], 2)
        self.assertEqual(
            found[0]["fingerprint"], hashlib.sha256(secret.encode()).hexdigest()[:16]
        )
        self.assertNotIn(secret, json.dumps(found))
        self.assertEqual(
            set(found[0]), {"path", "line", "rule", "fingerprint", "status"}
        )

    def test_short_tokens_and_env_lookups_are_not_credentials(self):
        self.assertEqual(
            scan_text('sk-short; os.environ.get("OPENAI_API_KEY")', "x.py"), []
        )

    def test_placeholder_candidate_is_not_automatically_marked_safe(self):
        found = scan_text("redis://qa:" + "<password>" + "@localhost/0", "README.md")
        self.assertEqual(found[0]["status"], "needs_review")

    def test_distinct_credentials_have_distinct_fingerprints(self):
        a = scan_text("sk-" + "G" * 40, "x")[0]
        b = scan_text("sk-" + "H" * 40, "x")[0]
        self.assertNotEqual(a["fingerprint"], b["fingerprint"])


class ScopeAndReviewTests(unittest.TestCase):
    def test_private_and_parent_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in [
                "../outside.py",
                ".tmp/state.json",
                ".env",
                ".env.production",
                "node_modules/x.js",
            ]:
                with self.subTest(path=path), self.assertRaises(ValueError):
                    safe_file(root, path)
            self.assertEqual(safe_file(root, ".env.example"), root / ".env.example")

    def test_only_identical_reviewed_fingerprint_is_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_token = "sk-" + "J" * 40
            new_token = "sk-" + "K" * 40
            (root / "sample.py").write_text(old_token + "\n" + new_token)
            baseline = scan_text(old_token, "sample.py")
            baseline[0].update(
                status="reviewed_test_fixture", reason="Synthetic test only"
            )
            with patch(
                "secret_scan.subprocess.check_output",
                side_effect=[b"sample.py\0", b"a" * 40],
            ):
                report = scan_repository(root, reviewed=baseline)
            self.assertEqual(report["unreviewedCandidates"], 1)
            self.assertEqual(report["findings"][1]["status"], "needs_review")
            self.assertNotIn(old_token, json.dumps(report))
            self.assertNotIn(new_token, json.dumps(report))

    def test_unknown_binary_and_private_files_are_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "good.py").write_text("print(1)")
            (root / "bad.py").write_bytes(b"\xff\xfe\xff")
            with patch(
                "secret_scan.subprocess.check_output",
                side_effect=[b"good.py\0bad.py\0.env\0", b"b" * 40],
            ):
                report = scan_repository(root)
            self.assertEqual(report["filesScanned"], 1)
            self.assertEqual(report["excludedFiles"], 2)


if __name__ == "__main__":
    unittest.main()
