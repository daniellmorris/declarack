"""Environment forms preserve source ownership and shared review safeguards."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from backend import server
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.environments import EnvironmentEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration_store import FileSettings, FolderSettings
from backend.errors import OperationError


class EnvironmentEditing(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "config"
        self.config.mkdir()
        self.source = self.config / "00-base.yaml"
        self.source.write_text(
            "targets:\n  host:\n    connection: docker_socket\n    socket: /tmp/docker.sock\n    features: [containers]\n"
        )
        self.settings = FolderSettings(self.config, True)
        self.dashboard = server.load_dashboard(self.config)
        self.editor = ConfigurationEditor(
            self.settings, self.dashboard, ConfigurationHistory(self.root / "data")
        )
        self.service = EnvironmentEditor(self.editor)

    def body(self, identifier="root", **extra):
        environment = next(
            entry
            for entry in self.service.catalog()["environments"]
            if entry["id"] == "root"
        )
        value = {
            key: item
            for key, item in environment.items()
            if key not in ("id", "owners")
        }
        value["label"] = "Platform"
        if identifier != "root":
            value["navigation"] = []
        return {
            "id": identifier,
            "environment": value,
            "revision": self.settings.read()["revision"],
            "path": "90-environments.yaml",
            **extra,
        }

    def test_implicit_root_edit_preserves_generated_groups_and_requires_review(self):
        body = self.body()
        result = self.service.draft(body)
        proposed = yaml.safe_load(result["draft"]["yaml"])
        self.assertEqual(proposed["environments"]["root"]["label"], "Platform")
        self.assertIn("host", proposed["environments"])
        self.assertFalse((self.config / "90-environments.yaml").exists())
        with self.assertRaises(OperationError):
            self.editor.save(result["draft"])
        saved = self.editor.save(
            {**result["draft"], "digest": result["review"]["digest"]}
        )
        self.assertTrue(saved["local"])
        self.assertEqual(self.dashboard.environments[0]["label"], "Home")
        self.assertEqual(
            server.load_dashboard(self.config).environments[0]["label"], "Platform"
        )
        self.assertTrue(self.editor.history.list(self.settings))

    def test_owner_is_selected_even_when_another_file_is_requested(self):
        self.source.write_text(
            self.source.read_text()
            + "environments:\n  prod:\n    label: Production\n    targets: [host]\n"
        )
        body = self.body("prod")
        result = self.service.draft(body)
        self.assertEqual(result["draft"]["path"], "00-base.yaml")
        self.assertIn("targets", yaml.safe_load(result["draft"]["yaml"]))
        self.assertTrue(result["draft"]["existing"])

    def test_split_definitions_are_blocked_and_reported(self):
        self.source.write_text(
            self.source.read_text() + "environments:\n  root:\n    label: Home\n"
        )
        (self.config / "10-extra.yaml").write_text(
            "environments:\n  root:\n    pages: []\n"
        )
        self.assertEqual(
            self.service.catalog()["environments"][0]["owners"],
            ["00-base.yaml", "10-extra.yaml"],
        )
        with self.assertRaisesRegex(OperationError, "multiple files"):
            self.service.draft(self.body())

    def test_creation_and_membership_validation(self):
        body = self.body("team", create=True)
        result = self.service.draft(body)
        self.assertIn("team", yaml.safe_load(result["draft"]["yaml"])["environments"])
        for patch in (
            {"id": "root", "create": True},
            {"id": "missing", "create": False},
            {"revision": "stale"},
        ):
            with self.subTest(patch=patch), self.assertRaises(OperationError):
                self.service.draft({**body, **patch})
        body["environment"]["targets"] = ["missing"]
        with self.assertRaises(OperationError):
            self.service.draft(body)

    def test_single_file_retains_other_sections_and_read_only_cannot_save(self):
        self.settings = FileSettings(self.source, False)
        editor = ConfigurationEditor(self.settings, self.dashboard, self.editor.history)
        service = EnvironmentEditor(editor)
        self.assertFalse(service.catalog()["editable"])
        body = self.body()
        body["revision"] = self.settings.read()["revision"]
        result = service.draft(body)
        self.assertIn("targets", yaml.safe_load(result["draft"]["yaml"]))
        with self.assertRaises(OperationError):
            editor.save({**result["draft"], "digest": result["review"]["digest"]})

    def test_stale_review_cannot_overwrite_external_changes(self):
        result = self.service.draft(self.body())
        self.source.write_text(self.source.read_text() + "# external edit\n")
        with self.assertRaises(OperationError):
            self.editor.save({**result["draft"], "digest": result["review"]["digest"]})

    def test_http_routes_generate_review_without_writing_and_reject_stale_sources(self):
        from unittest.mock import patch

        with patch.multiple(
            server,
            SETTINGS=self.settings,
            DASHBOARD=self.dashboard,
            DATA=self.root / "api-data",
            DEMO=True,
        ):
            client = server.app.test_client()
            catalog = client.get("/api/v1/settings/environments")
            self.assertEqual(catalog.status_code, 200)
            self.assertEqual(catalog.json["environments"][0]["id"], "root")
            headers = {"X-Declarack-Action": "1"}
            review = client.post(
                "/api/v1/settings/environments/review",
                json=self.body(),
                headers=headers,
            )
            self.assertEqual(review.status_code, 200, review.json)
            self.assertFalse((self.config / "90-environments.yaml").exists())
            response = client.post(
                "/api/v1/settings/environments/review",
                json={**self.body(), "revision": "old"},
                headers=headers,
            )
            self.assertEqual(response.status_code, 409)
