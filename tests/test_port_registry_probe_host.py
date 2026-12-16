"""
Tests for the address PortRegistry._probe_port_free() binds (scripts/port_registry.py).

The probe used to bind "" (every network interface), which CodeQL flags as
py/bind-socket-all-network-interfaces. It now binds 127.0.0.1, where the live
surface tester reaches the dev server (http://localhost:<port>). Kept apart from
tests/test_port_registry.py, which sits at the file-size limit.
"""

import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
import port_registry as pr_module  # noqa: E402


class TestProbeHost(unittest.TestCase):
    """The free-port probe binds the loopback address only."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(self._tmpdir.name)
        config_file = tmp / "skills_config.json"
        config_file.write_text(json.dumps({"live_surface_testing": {"enabled": True}}))
        self.reg = pr_module.PortRegistry(
            config_path=str(config_file),
            registry_path=str(tmp / ".live_surface_testing" / "port_registry.json"),
        )

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_probe_binds_loopback_not_every_interface(self):
        """The probe binds 127.0.0.1, never "" (all interfaces)."""
        with mock.patch("socket.socket") as mock_socket_cls:
            mock_sock = mock.MagicMock()
            mock_socket_cls.return_value = mock_sock
            self.reg._probe_port_free(8200)
        mock_sock.bind.assert_called_once_with(("127.0.0.1", 8200))

    def test_probe_reports_a_port_held_on_loopback_as_in_use(self):
        """A real listener on 127.0.0.1 makes the probe report the port busy,
        and the port is free again once the listener closes."""
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            self.assertFalse(self.reg._probe_port_free(port))
        finally:
            listener.close()
        self.assertTrue(self.reg._probe_port_free(port))
