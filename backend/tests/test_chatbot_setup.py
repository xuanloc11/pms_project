"""Encryption initialization preserves DB credentials and existing keys."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from dotenv import dotenv_values

from scripts import configure_chatbot as setup


class ChatbotSetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / ".env"
        self.path.write_text(
            "DATABASE_URL='postgresql://user:secret@localhost/pms_local'\nAPP_ENV=development\n",
            encoding="utf-8",
        )
        patcher = patch.dict(setup.os.environ, {}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_new_key_is_hidden_valid_and_preserves_database_url(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            setup.initialize_storage(self.path)
        values = dotenv_values(self.path)
        Fernet(values["AI_SETTINGS_ENCRYPTION_KEY"].encode())
        self.assertEqual(values["DATABASE_URL"], "postgresql://user:secret@localhost/pms_local")
        self.assertNotIn(values["AI_SETTINGS_ENCRYPTION_KEY"], output.getvalue())
        before = self.path.read_bytes()
        with contextlib.redirect_stdout(output):
            setup.initialize_storage(self.path)
        self.assertEqual(self.path.read_bytes(), before)

    def test_injected_newline_does_not_modify_environment(self):
        original = self.path.read_bytes()
        with self.assertRaises(ValueError):
            setup.update_env(self.path, {"AI_SETTINGS_ENCRYPTION_KEY": "fake\nDATABASE_URL=other"})
        self.assertEqual(self.path.read_bytes(), original)

    def test_failed_atomic_replace_preserves_file_and_cleans_temporary_key(self):
        original = self.path.read_bytes()
        with patch.object(setup.os, "replace", side_effect=OSError("locked")):
            with self.assertRaises(OSError):
                setup.initialize_storage(self.path)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_production_file_is_not_modified(self):
        with patch.dict(setup.os.environ, {"APP_ENV": "production"}):
            with self.assertRaises(ValueError):
                setup.initialize_storage(self.path)
