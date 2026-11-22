import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.credentials import Credentials
from backend.errors import ConfigError, OperationError
from backend.server import load_dashboard
from backend.ssh_transport import TunnelPool, TunnelSpec


class ManagedTunnel(unittest.TestCase):
    def test_forwards_only_the_configured_manager_socket(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            for file in ("identity", "known_hosts"):
                (path / file).touch()
            spec = TunnelSpec.from_settings({
                "host": "manager.example.com", "credential": "ssh", "port": 2222,
                "_credentials":Credentials({'ssh':{'type':'ssh','username':'dashboard','private_key':{'file':str(path/'identity')},'known_hosts':{'file':str(path/'known_hosts')}}}),
            })
            command = spec.command("/tmp/private.sock")
            self.assertEqual(command[-2:], ["--", "manager.example.com"])
            self.assertIn("/tmp/private.sock:/var/run/docker.sock", command)
            self.assertIn("ServerAliveInterval=15", command)
            self.assertIn("ExitOnForwardFailure=yes", command)
            self.assertIn("StrictHostKeyChecking=yes", command)

    def test_reuses_tunnel_and_retires_removed_connection(self):
        spec = TunnelSpec(("ssh", "--", "manager"), "/var/run/docker.sock")
        pool = TunnelPool()
        with patch("backend.ssh_transport.Tunnel") as tunnel:
            tunnel.return_value.socket.return_value = "/private/docker.sock"
            self.assertEqual(pool.socket(spec), "/private/docker.sock")
            self.assertEqual(pool.socket(spec), "/private/docker.sock")
            tunnel.assert_called_once_with(spec)
            pool.retain(set())
            tunnel.return_value.close.assert_called_once_with()
            with self.assertRaises(OperationError):
                pool.socket(spec)

    def test_target_cannot_configure_a_local_socket_and_a_tunnel(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "dashboard.yaml"
            file.write_text("""targets:
  prod:
    connection: docker_socket
    socket: /var/run/docker.sock
    ssh_tunnel: {}
""")
            with self.assertRaisesRegex(ConfigError, "Choose a Docker socket"):
                load_dashboard(file)
