"""Guard accidental external IO even when a provider mock targets an old module."""

import socket
import unittest
from unittest.mock import patch

from scripts.test_network import loopback_only, require_loopback


class TestNetworkIsolation(unittest.TestCase):
    def test_only_explicit_loopback_addresses_are_accepted(self):
        for host in ("127.0.0.1", "::1", "localhost"):
            require_loopback((host, 5432))
        for host in (
            "api.openai.com",
            "staging.channex.io",
            "192.0.2.1",
            "127.0.0.1.attacker.invalid",
        ):
            with self.subTest(host=host), self.assertRaises(OSError):
                require_loopback((host, 443))

    def test_external_connect_cannot_reach_the_original_socket(self):
        with socket.socket() as client, loopback_only():
            with self.assertRaises(OSError):
                client.connect(("192.0.2.1", 443))
            with self.assertRaises(OSError):
                client.connect_ex(("192.0.2.1", 443))
            with self.assertRaises(OSError):
                socket.create_connection(("api.openai.com", 443))

    def test_loopback_transport_remains_usable_and_guard_restores_it(self):
        with patch.object(socket, "create_connection", return_value="fixture") as original:
            with loopback_only():
                self.assertEqual(socket.create_connection(("127.0.0.1", 12345)), "fixture")
            self.assertIs(socket.create_connection, original)
