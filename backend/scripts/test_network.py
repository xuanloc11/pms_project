"""Test-only network isolation. Production never imports this module."""

import ipaddress
import socket
from contextlib import contextmanager
from unittest.mock import patch


def require_loopback(address):
    if not isinstance(address, tuple):
        return  # Local Unix-domain sockets have no remote network peer.
    host = address[0]
    if host == "localhost":
        return
    try:
        if ipaddress.ip_address(host).is_loopback:
            return
    except ValueError:
        pass
    raise OSError("Tests may connect only to loopback fixtures; external provider IO is blocked")


@contextmanager
def loopback_only():
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_create = socket.create_connection

    def connect(sock, address):
        require_loopback(address)
        return original_connect(sock, address)

    def connect_ex(sock, address):
        require_loopback(address)
        return original_connect_ex(sock, address)

    def create(address, *args, **kwargs):
        require_loopback(address)
        return original_create(address, *args, **kwargs)

    with (
        patch.object(socket.socket, "connect", connect),
        patch.object(socket.socket, "connect_ex", connect_ex),
        patch.object(socket, "create_connection", create),
    ):
        yield
