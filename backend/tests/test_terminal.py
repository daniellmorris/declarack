import base64
import os
import pty
import unittest
from unittest.mock import patch

from backend.container_terminal import Terminals
from backend.dashboard_core import OperationError
from backend import server


class ContainerTerminals(unittest.TestCase):
    def setUp(self):
        # Avoid starting a cleanup thread in tests.
        with patch('backend.container_terminal.threading.Thread'):
            self.pool = Terminals(limit=1)

    def tearDown(self):
        for token in list(self.pool.sessions):
            self.pool.run('/tmp/docker.sock', 'close', {'session': token})

    def test_open_is_argument_based_bounded_and_scoped(self):
        process = unittest.mock.Mock()
        process.poll.return_value = None
        values = {'id': 'a' * 64, 'shell': '/bin/sh', 'user': '1000', 'cols': 80, 'rows': 24}
        with patch('backend.container_terminal.subprocess.Popen', return_value=process) as launch:
            token = self.pool.run('/tmp/docker.sock', 'open', values)['session']
        self.assertEqual(launch.call_args.args[0], ['docker', '--host', 'unix:///tmp/docker.sock', 'exec', '-it', '--user', '1000', 'a' * 64, '/bin/sh'])
        with self.assertRaises(OperationError):
            self.pool.run('/different.sock', 'read', {'session': token})
        with self.assertRaises(OperationError):
            self.pool.run('/tmp/docker.sock', 'open', values)
        self.pool.run('/tmp/docker.sock', 'resize', {'session': token, 'cols': 100, 'rows': 30})
        process.send_signal.assert_called_once_with(__import__('signal').SIGWINCH)
        self.pool.run('/tmp/docker.sock', 'close', {'session': token})
        self.assertFalse(self.pool.sessions)
        process.terminate.assert_called_once()

    def test_reads_binary_output_and_rejects_large_input(self):
        master, slave = pty.openpty()
        os.set_blocking(master, False)
        process = unittest.mock.Mock()
        process.poll.return_value = None
        self.pool.sessions['test'] = {'fd': master, 'socket': '/tmp/docker.sock', 'process': process, 'touched': 0}
        try:
            os.write(slave, b'hello terminal\n')
            output = self.pool.run('/tmp/docker.sock', 'read', {'session': 'test'})
            self.assertIn(b'hello terminal', base64.b64decode(output['data']))
            self.assertEqual(self.pool.sessions['test']['touched'], 0)
            with self.assertRaises(OperationError):
                self.pool.run('/tmp/docker.sock', 'write', {'session': 'test', 'data': 'x' * 8193})
        finally:
            os.close(slave)

    def test_service_restart_preserves_spec_and_uses_version(self):
        spec = {'Name': 'web', 'TaskTemplate': {'ForceUpdate': 2, 'ContainerSpec': {'Image': 'example'}}}
        with patch('backend.server.docker') as call:
            call.return_value = {'Spec': spec, 'Version': {'Index': 7}}
            server.apply_docker_update(call, 'services', 'a' * 25, 'restart', {})
        self.assertEqual(spec['TaskTemplate']['ForceUpdate'], 3)
        self.assertEqual(spec['TaskTemplate']['ContainerSpec']['Image'], 'example')
        self.assertIn('/update?version=7', call.call_args.args[0])


class TerminalConfiguration(unittest.TestCase):
    def test_demo_refuses_terminal_and_standalone_grouping(self):
        from backend.dashboard_core import Dashboard, discover
        from pathlib import Path
        root = Path(__file__).resolve().parents[1] / "adapters"
        dashboard = Dashboard({"targets": {"demo": {"connection": "docker_socket", "socket": "/tmp/docker.sock", "features": ["containers", "networks", "volumes"]}}}, discover([root], {"demo_mode": True}))
        features = dashboard.public()["targets"][0]["features"]
        self.assertTrue(all(feature["group"] == "Engine" for feature in features))
        with self.assertRaisesRegex(OperationError, "demo mode"):
            dashboard.run("demo", "containers.terminal.open", {"id": "a" * 64, "shell": "/bin/sh", "cols": 80, "rows": 24})
        with self.assertRaises(OperationError):
            dashboard.run("demo", "containers.terminal.open", {"id": "a" * 64, "shell": "sh; other-command", "cols": 80, "rows": 24})
