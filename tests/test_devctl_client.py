# SPDX-License-Identifier: GPL-3.0-or-later
"""devctl_client's connect() and socket clean-up, without d2d. Run with: python3 tests/test_devctl_client.py"""
import ctypes
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock

import devctl_client


class Server:
    """A Unix socket bound at `path`, not listening yet. Winsock's through ctypes where Python has no AF_UNIX."""

    def __init__(self, path):
        self._python = hasattr(socket, "AF_UNIX")
        if self._python:
            self._socket = socket.socket(socket.AF_UNIX)
            self._socket.bind(path)
            return
        self._ws2 = ctypes.WinDLL("ws2_32", use_last_error=True)
        self._ws2.socket.restype = ctypes.c_size_t
        self._ws2.bind.argtypes = (ctypes.c_size_t, ctypes.c_void_p, ctypes.c_int)
        self._ws2.listen.argtypes = (ctypes.c_size_t, ctypes.c_int)
        self._ws2.closesocket.argtypes = (ctypes.c_size_t,)
        self._socket = self._ws2.socket(1, 1, 0)   # AF_UNIX, SOCK_STREAM
        address = devctl_client._SockaddrUn(1, os.fsencode(path))
        if self._ws2.bind(self._socket, ctypes.byref(address), ctypes.sizeof(address)) != 0:
            raise OSError(f"bind {path}: winsock error {ctypes.get_last_error()}")

    def listen(self):
        if self._python:
            self._socket.listen(1)
        elif self._ws2.listen(self._socket, 1) != 0:
            raise OSError(f"listen: winsock error {ctypes.get_last_error()}")

    def close(self):
        """The socket file stays, as a killed d2d's does."""
        if self._python:
            self._socket.close()
        else:
            self._ws2.closesocket(self._socket)


class ConnectTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="d2d_")
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "s")   # short: a socket path has about 100 bytes

    def test_waits_for_a_bound_socket_to_listen(self):
        server = Server(self.path)
        self.addCleanup(server.close)
        listening = threading.Timer(0.3, server.listen)
        listening.start()
        self.addCleanup(listening.join)
        devctl_client.connect(self.path, 5).close()

    def test_a_socket_that_never_listens_is_refused_within_the_bound(self):
        server = Server(self.path)
        self.addCleanup(server.close)
        began = time.monotonic()
        with self.assertRaises(ConnectionRefusedError):
            devctl_client.connect(self.path, 5, refused_for=0.3)
        self.assertGreaterEqual(time.monotonic() - began, 0.25)
        self.assertLess(time.monotonic() - began, 3)   # the bound and a slow machine's slack


class StaleSocketTests(unittest.TestCase):
    def test_isolated_removes_only_this_process_ids_sockets(self):
        with tempfile.TemporaryDirectory(prefix="d2d_") as directory, mock.patch.object(tempfile, "tempdir", directory):
            ours, other = (os.path.join(directory, f"d2d_test_{pid}.sock") for pid in (os.getpid(), f"{os.getpid()}0"))
            for path in (ours, other):
                Server(path).close()
                self.assertTrue(os.path.exists(path))
            devctl_client.isolated(directory)
            self.assertFalse(os.path.exists(ours))
            self.assertTrue(os.path.exists(other))


if __name__ == "__main__":
    unittest.main()
