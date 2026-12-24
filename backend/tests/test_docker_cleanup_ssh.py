import unittest
from unittest.mock import Mock, patch

from backend.adapters.docker.cleanup import candidates, remove
from backend.adapters.ssh import diagnostics
from backend.api_support import ApiError
from backend.errors import OperationError


class DockerCleanupTests(unittest.TestCase):
    def test_estimate_failure_keeps_safe_inventory_available(self):
        def read(path):
            if path.startswith("/containers/json"):
                return [
                    {"Id": "stopped", "State": "exited", "ImageID": "referenced"},
                    {"Id": "running", "State": "running"},
                    {"Id": "compose", "State": "exited", "Labels": {"com.docker.compose.project": "test"}},
                ]
            if path == "/system/df":
                raise ApiError("Snapshot missing", 502)
            return [{"Id": "referenced"}, {"Id": "dangling"}]

        output = candidates(read)
        self.assertEqual([row["id"] for row in output], ["stopped", "dangling"])
        self.assertTrue(all(row["bytes"] is None for row in output))

    def test_changed_container_and_retagged_image_are_not_removed(self):
        running = Mock(return_value={"State": {"Status": "running"}})
        with self.assertRaisesRegex(OperationError, "no longer eligible"):
            remove(running, "container", "0" * 64)
        running.assert_called_once_with("/containers/" + "0" * 64 + "/json")

        tagged = Mock(return_value=[])
        with self.assertRaisesRegex(OperationError, "no longer dangling"):
            remove(tagged, "image", "sha256:" + "0" * 64)
        self.assertEqual(tagged.call_count, 1)


class SSHDiagnosticsTests(unittest.TestCase):
    def test_probe_keeps_host_tools_optional(self):
        with patch.object(diagnostics, "run_command", return_value=b"systemctl\njournalctl\n"):
            self.assertIn("systemctl, journalctl", diagnostics.probe(["ssh"])["message"])

    def test_failed_units_and_exact_bounded_journal(self):
        with patch.object(diagnostics, "run_command", return_value=b"example.service loaded failed failed Example app\n"):
            rows = diagnostics.execute(["ssh"], {"action": "failed"}, {})
        self.assertEqual(rows, [{
            "unit": "example.service", "load": "loaded", "active": "failed",
            "state": "failed", "description": "Example app",
        }])
        with patch.object(diagnostics, "run_command", return_value=b"example exit\n") as run:
            result = diagnostics.execute(["ssh"], {"action": "journal"}, {"unit": "example.service"})
            self.assertEqual(result, {"text": "example exit\n"})
            self.assertIn("--lines=100", run.call_args.args[0][-1])
            self.assertIn("--unit=example.service", run.call_args.args[0][-1])
            with self.assertRaises(OperationError):
                diagnostics.execute(["ssh"], {"action": "journal"}, {"unit": "*.service"})
            self.assertEqual(run.call_count, 1)
