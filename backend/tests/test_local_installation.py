"""Reject tampered binaries and unidentified databases before executing setup."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import install_postgres_windows as installer
from scripts import local_test_database as database


class LocalInstallationSafetyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name, value in (
            ("ROOT", self.root),
            ("INSTALL", self.root / "pgsql"),
            ("RECORD", self.root / "installation.json"),
        ):
            patcher = patch.object(installer, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def installed(self):
        binary = installer.INSTALL / "bin" / "postgres.exe"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"synthetic verified bytes")
        installer.RECORD.write_text(
            json.dumps(
                {
                    "source": installer.URL,
                    "archiveSha256": installer.SHA256,
                    "binaryHashes": {"bin/postgres.exe": installer.digest(binary)},
                }
            ),
            encoding="utf-8",
        )
        return binary

    def test_changed_binary_stops_before_any_process_execution(self):
        binary = self.installed()
        binary.write_bytes(b"modified")
        with patch.object(installer.subprocess, "run") as process:
            with self.assertRaises(installer.IntegrityError):
                installer.verify_installed()
        process.assert_not_called()

    def test_added_native_library_is_not_trusted(self):
        binary = self.installed()
        (binary.parent / "unexpected.dll").write_bytes(b"unknown")
        with self.assertRaises(installer.IntegrityError):
            installer.verify_installed()

    def test_archive_checksum_mismatch_prevents_extraction_and_execution(self):
        archive = self.root / "download.zip"
        archive.write_bytes(b"tampered download")
        with (
            patch.object(installer.sys, "platform", "win32"),
            patch.object(
                installer.urllib.request,
                "urlopen",
                return_value=io.BytesIO(installer.SHA256.encode("ascii")),
            ),
            patch.object(installer.zipfile, "ZipFile") as extraction,
            patch.object(installer.subprocess, "run") as process,
        ):
            with self.assertRaises(installer.IntegrityError):
                installer.install(archive)
        extraction.assert_not_called()
        process.assert_not_called()
        self.assertEqual(archive.read_bytes(), b"tampered download")

    def test_archive_cannot_escape_installation_directory(self):
        for member in ("../outside.exe", "pgsql/../../../outside.dll"):
            with self.subTest(member=member), self.assertRaises(installer.IntegrityError):
                installer.safe_member(member, self.root)

    def test_existing_unrecorded_database_is_preserved(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.execute.return_value.fetchone.return_value = (1,)
        record = self.root / "test-database.json"
        with (
            patch.object(database, "RECORD", record),
            patch.object(database.pg, "connect", return_value=connection),
            patch.object(database, "execute_file") as sql,
        ):
            with self.assertRaises(database.pg.SetupError):
                database.create({"port": 15432}, self.root)
        sql.assert_not_called()
        self.assertEqual(connection.execute.call_count, 1)
        self.assertFalse(record.exists())
