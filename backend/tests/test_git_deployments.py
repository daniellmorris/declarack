import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.adapters.docker.git_deployments import GitDeployments, tracking_store
from backend.storage import Storage


class TrackedGitDeployments(unittest.TestCase):
    def test_poll_skips_deployed_commit_and_waits_for_an_accepted_run(self):
        with tempfile.TemporaryDirectory() as directory:
            storage = Storage(directory)
            self.addCleanup(storage.engine.dispose)
            target = {"_storage": "host"}
            source = {
                "type": "git",
                "git_url": "https://github.com/example/repo.git",
                "ref": "refs/heads/main",
                "git_path": "compose.yaml",
                "credential": "",
                "auto_deploy": True,
            }
            documents = storage.documents("docker.compose", "host")
            documents.put_json("fixture", {**source, "commit": "old"})
            dashboard = SimpleNamespace(
                targets={
                    "host": (
                        {},
                        target,
                        "docker_standalone",
                        {"compose.preview": {}, "compose.up": {}},
                    ),
                }
            )
            store = Mock()
            store.start.return_value = {"run_id": "accepted"}
            store.get.return_value = {"status": "running"}
            tracker = GitDeployments(
                lambda: dashboard, storage, lambda: store, Mock(), Mock()
            )
            with patch(
                "backend.adapters.docker.git_deployments.branch_head",
                return_value="old",
            ):
                tracker.poll()
            store.start.assert_not_called()
            with patch(
                "backend.adapters.docker.git_deployments.branch_head",
                return_value="new",
            ):
                tracker.poll()
                tracker.poll()
            store.start.assert_called_once()
            self.assertEqual(
                tracking_store(storage, target).get_json("fixture")["run_id"],
                "accepted",
            )
            documents.put_json("fixture", {**source, "auto_deploy": False})
            with patch("backend.adapters.docker.git_deployments.branch_head") as head:
                tracker.poll()
            head.assert_not_called()
