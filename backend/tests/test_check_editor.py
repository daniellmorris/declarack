"""Guided check setup preserves scheduler safety and reviewed source ownership."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

from backend import server
from backend.configuration.checks import CheckEditor
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration_store import FolderSettings
from backend.errors import ConfigError, OperationError


class CheckEditing(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "config"
        self.config.mkdir()
        self.source = self.config / "00-base.yaml"
        self.source.write_text(
            "targets:\n  host:\n    connection: docker_socket\n    socket: /tmp/docker.sock\n    pages: [containers]\n"
        )
        self.settings = FolderSettings(self.config, True)
        self.dashboard = server.load_dashboard(self.config)
        self.editor = ConfigurationEditor(
            self.settings, self.dashboard, ConfigurationHistory(self.root / "data")
        )
        self.service = CheckEditor(self.editor)

    def body(self, **extra):
        return {
            "id": "uptime",
            "create": True,
            "revision": self.settings.read()["revision"],
            "path": "50-checks.yaml",
            "profile": {"target": "host", "every": 60},
            **extra,
        }

    def test_create_review_save_and_separate_activation(self):
        catalog = self.service.catalog()
        self.assertEqual(catalog["form"]["fields"][0]["key"], "target")
        result = self.service.draft(self.body())
        self.assertFalse((self.config / "50-checks.yaml").exists())
        with self.assertRaises(OperationError):
            self.editor.save(result["draft"])
        self.editor.save({**result["draft"], "digest": result["review"]["digest"]})
        self.assertNotIn("uptime", self.dashboard.checks)
        self.assertIn("uptime", server.load_dashboard(self.config).checks)
        with self.assertRaises(OperationError):
            self.service.draft(self.body())

    def test_edit_owning_document_and_preserve_advanced_profile(self):
        path = self.config / "60-existing.yaml"
        path.write_text(
            yaml.safe_dump(
                {
                    "checks": {
                        "uptime": {
                            "target": "host",
                            "every": "2m",
                            "notification_template": {"body": "Custom"},
                        }
                    },
                    "batches": {},
                }
            )
        )
        form = self.service.catalog("uptime")
        self.assertFalse(form["creating"])
        self.assertEqual(form["entry"]["every"], 120)
        self.assertEqual(form["entry"]["path"], "60-existing.yaml")
        profile = {**form["entry"]["profile"], "every": 90}
        result = self.service.draft(
            self.body(create=False, path="wrong.yaml", profile=profile)
        )
        proposed = yaml.safe_load(result["draft"]["yaml"])
        self.assertEqual(result["draft"]["path"], "60-existing.yaml")
        self.assertEqual(
            proposed["checks"]["uptime"]["notification_template"], {"body": "Custom"}
        )
        self.assertIn("batches", proposed)
        (self.config / "70-duplicate.yaml").write_text(
            "checks:\n  uptime:\n    every: 30\n"
        )
        with self.assertRaises(OperationError):
            self.service.catalog("uptime")

    def test_probe_fields_and_unsafe_operation_rejection(self):
        options = self.service.options({"kind": "operations", "target": "host"})
        self.assertIn("containers.list", [item["id"] for item in options])
        self.assertNotIn("containers.remove", [item["id"] for item in options])
        form = self.service.form({"target": "host", "operation": "containers.inspect"})
        self.assertIn("input_id", [field["key"] for field in form["form"]["fields"]])
        for profile in (
            {"target": "host", "operation": "containers.remove"},
            {"target": "host", "every": 1},
            {"target": "missing"},
        ):
            with self.subTest(profile=profile), self.assertRaises(OperationError):
                self.service.draft(self.body(profile=profile))
        with self.assertRaises(OperationError):
            self.service.form({"target": "host", "operation": "containers.remove"})
        with self.assertRaises(OperationError):
            self.service.form({"target": "host", "revision": "stale"})

    def test_edit_uses_effective_defaults_instead_of_new_check_defaults(self):
        (self.config / "50-checks.yaml").write_text(
            "checks:\n  uptime:\n    target: host\n"
        )
        result = self.service.catalog("uptime")
        self.assertEqual(result["entry"]["title"], "uptime")
        self.assertEqual(result["entry"]["failure_threshold"], 1)
        self.assertEqual(result["form"]["defaults"]["failure_threshold"], 2)

    def test_probe_test_has_no_save_history_or_scheduler_side_effects(self):
        original = self.settings.read()
        with patch("backend.configuration.checks.probe", return_value=True) as execute:
            result = self.service.test(self.body())
        self.assertTrue(result["ok"])
        execute.assert_called_once()
        self.assertEqual(self.settings.read()["revision"], original["revision"])
        self.assertFalse((self.config / "50-checks.yaml").exists())
        self.assertFalse(self.editor.history.list(self.settings))
        with patch("backend.configuration.checks.probe") as execute:
            with self.assertRaises(OperationError):
                self.service.test(self.body(profile={"target": "host", "every": 1}))
        execute.assert_not_called()

    def test_installation_can_replace_form_and_invalid_expression_fails_load(self):
        custom = {
            "checks-select": {"title": "Custom monitoring", "fields": [], "actions": []}
        }
        path = self.config / "90-forms.yaml"
        path.write_text(yaml.safe_dump({"configuration_forms": custom}))
        self.assertEqual(self.service.catalog()["form"]["title"], "Custom monitoring")
        custom["checks-select"]["initial"] = {"bad": "["}
        path.write_text(yaml.safe_dump({"configuration_forms": custom}))
        with self.assertRaises(ConfigError):
            server.load_dashboard(self.config)
