import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.adapters.docker.git_deployments import (
    INTERRUPTED,
    GitDeployments,
    tracking_store,
)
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
            store.start.side_effect = lambda **args: {"run_id": args["run_id"]}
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
                store.start.call_args.kwargs["run_id"],
            )
            first_id = store.start.call_args.kwargs["run_id"]
            with patch(
                "backend.adapters.docker.git_deployments.branch_head",
                return_value="intermediate",
            ):
                tracker.poll()
                store.start.assert_called_once()
            with patch(
                "backend.adapters.docker.git_deployments.branch_head",
                return_value="newest",
            ):
                restarted = GitDeployments(
                    lambda: dashboard, storage, lambda: store, Mock(), Mock()
                )
                restarted.poll()
                store.start.assert_called_once()
                self.assertEqual(
                    tracking_store(storage, target).get_json("fixture")["commit"],
                    "newest",
                )
                store.get.return_value = {"status": "interrupted"}
                restarted.poll()
            self.assertEqual(store.start.call_count, 2)
            self.assertNotEqual(store.start.call_args.kwargs["run_id"], first_id)
            self.assertEqual(
                store.start.call_args.kwargs["metadata"]["commit"], "newest"
            )
            status = tracking_store(storage, target)
            row = status.get_json("fixture")
            row["attempt"]["started_at"] -= 600
            status.put_json("fixture", row)
            with patch(
                "backend.adapters.docker.git_deployments.branch_head",
                return_value="newest",
            ):
                restarted.poll()
                self.assertEqual(store.start.call_count, 2)
                self.assertEqual(status.get_json("fixture")["state"], INTERRUPTED)
                documents.put_json("fixture", {**source, "commit": "newest"})
                restarted.poll()
                self.assertEqual(store.start.call_count, 2)
                self.assertEqual(status.get_json("fixture")["state"], "Up to date")
            documents.put_json("fixture", {**source, "auto_deploy": False})
            with patch("backend.adapters.docker.git_deployments.branch_head") as head:
                tracker.poll()
            head.assert_not_called()
