"""Template contracts shared with the offline demo and real outbox behavior."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import yaml

from backend.checks import CheckEngine
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration.notifications import NotificationEditor
from backend.configuration_store import FileSettings
from backend.errors import ConfigError, OperationError
from backend.notification_templates import DEFAULTS, preview
from backend.tests import test_notifications


class TemplateContracts(unittest.TestCase):
    setUp = test_notifications.Notifications.setUp
    load = test_notifications.Notifications.load
    rows = test_notifications.Notifications.rows

    def test_shared_preview_contract_and_invalid_placeholders(self):
        fixture = json.loads(
            (Path(__file__).parent / "fixtures/notification_templates.json").read_text()
        )
        for case in fixture["valid"]:
            config = case["config"]
            dashboard = SimpleNamespace(
                checks={
                    key: {"id": key, **value}
                    for key, value in config.get("checks", {}).items()
                },
                targets={
                    key: (value, {}, {}, {})
                    for key, value in config.get("targets", {}).items()
                },
                notification_defaults={
                    **DEFAULTS,
                    **config.get("notification_defaults", {}),
                },
            )
            result = preview(case["body"], dashboard)
            self.assertEqual(result["title"], case["title"])
            self.assertEqual(result["body"], case["text"])
            self.assertTrue(result["sample"])
        for body in fixture["invalid"]:
            with self.subTest(body=body), self.assertRaises(OperationError):
                preview(body, self.dashboard)
        self.assertEqual(self.rows(), [])

    def test_defaults_override_and_queued_messages_are_frozen(self):
        self.config["notification_defaults"] = {
            "title": "Global {check_title} {event}",
            "body": "{target_label} {checked_at} {duration_ms}ms {failure_count} failures {check_url}",
            "base_url": "https://declarack.example.com",
        }
        self.config["targets"]["host"]["label"] = "My host"
        self.config["checks"]["ready"]["notification_template"] = {
            "title": "Specific {event}"
        }
        self.dashboard = self.load()
        checks = CheckEngine(
            self.engine.storage, lambda: self.dashboard, notifications=self.engine
        )
        self.dashboard.probe = Mock(side_effect=RuntimeError("sensitive upstream data"))
        checks.run("ready")
        checks.run("ready")
        failed = self.rows()[0]
        self.assertEqual(failed["title"], "Specific failing")
        self.assertIn("My host", failed["body"])
        self.assertIn("2 failures", failed["body"])
        self.assertIn("https://declarack.example.com/#/~checks/ready", failed["body"])
        self.assertNotIn("sensitive", failed["body"])
        before = checks.status("ready")["check"]
        self.config["notification_defaults"]["body"] = "Edited {event}"
        self.config["checks"]["ready"]["notification_template"] = {
            "title": "New {event}"
        }
        self.dashboard = self.load()
        after = checks.status("ready")["check"]
        for field in ("state", "failures", "successes", "revision", "checked"):
            self.assertEqual(before[field], after[field])
        provider = self.dashboard.registry.notification_providers["apprise"]
        with patch.object(provider, "send", return_value=True) as send:
            self.engine.deliver(self.engine.claim())
            self.assertEqual(
                send.call_args.args[1:3], (failed["title"], failed["body"])
            )
        self.dashboard.probe = Mock()
        checks.run("ready")
        checks.run("ready")
        self.assertEqual(self.rows()[0]["title"], "New recovered")
        self.assertEqual(self.rows()[0]["body"], "Edited recovered")

    def test_template_review_preserves_other_config_and_health_revision(self):
        settings = FileSettings(self.path, writable=True)
        editor = NotificationEditor(
            ConfigurationEditor(
                settings, self.dashboard, ConfigurationHistory(self.engine.storage)
            )
        )
        current = editor.catalog()
        revision = self.dashboard.checks["ready"]["revision"]
        body = {
            "revision": current["revision"],
            "template": {"title": "Alert: {check_title}"},
            "base_url": "https://declarack.example.com",
        }
        result = editor.templates(body)
        proposed = yaml.safe_load(result["draft"]["yaml"])
        self.assertEqual(proposed["checks"], self.config["checks"])
        self.assertEqual(
            proposed["notification_defaults"]["title"], "Alert: {check_title}"
        )
        self.assertEqual(self.config["notifications"], proposed["notifications"])
        self.assertEqual(self.path.read_text(), yaml.safe_dump(self.config))
        with self.assertRaises(OperationError):
            editor.templates({**body, "revision": "stale"})
        with self.assertRaises(OperationError):
            editor.templates({**body, "template": {"body": "{password}"}})
        override = editor.templates(
            {**body, "check": "ready", "template": {"body": "{event}"}}
        )
        self.config = yaml.safe_load(override["draft"]["yaml"])
        self.dashboard = self.load()
        self.assertEqual(self.dashboard.checks["ready"]["revision"], revision)
        removed = editor.templates(
            {
                **body,
                "revision": settings.read()["revision"],
                "check": "ready",
                "template": {},
            }
        )
        self.assertNotIn(
            "notification_template",
            yaml.safe_load(removed["draft"]["yaml"])["checks"]["ready"],
        )

    def test_invalid_active_template_rejected_and_default_messages_unchanged(self):
        for section in ("defaults", "check"):
            if section == "defaults":
                self.config["notification_defaults"] = {"body": "{credentials}"}
            else:
                self.config.pop("notification_defaults", None)
                self.config["checks"]["ready"]["notification_template"] = {
                    "title": "{check_title!r}"
                }
            with self.assertRaises(ConfigError):
                self.load()

    def test_folder_defaults_review_and_ambiguous_owners(self):
        from backend.configuration_store import FolderSettings

        folder = Path(self.temp.name) / "fragments"
        folder.mkdir()
        (folder / "00-base.yaml").write_text(yaml.safe_dump(self.config))
        settings = FolderSettings(folder, writable=True)
        editor = NotificationEditor(
            ConfigurationEditor(
                settings, self.dashboard, ConfigurationHistory(self.engine.storage)
            )
        )
        body = {
            "revision": settings.read()["revision"],
            "path": "45-notifications.yaml",
            "template": {"body": "{event}"},
        }
        result = editor.templates(body)
        self.assertFalse(result["draft"]["existing"])
        self.assertTrue(result["review"]["valid"])
        self.assertEqual(list(folder.iterdir()), [folder / "00-base.yaml"])
        (folder / "40-title.yaml").write_text(
            'notification_defaults:\n  title: "{event}"\n'
        )
        (folder / "45-body.yaml").write_text(
            'notification_defaults:\n  body: "{target}"\n'
        )
        with self.assertRaises(OperationError):
            editor.templates({**body, "revision": settings.read()["revision"]})

    def test_transition_uses_one_configuration_snapshot(self):
        self.config["notification_defaults"] = {"title": "Old {event}"}
        old = self.load()
        self.config["notification_defaults"] = {"title": "New {event}"}
        self.config["notifications"]["phone"]["label"] = "Changed destination"
        self.dashboard = self.load()
        supplier = Mock(side_effect=[old, self.dashboard])
        self.engine.dashboard = supplier
        with self.engine.transaction() as db:
            self.engine.enqueue_transition(db, old.checks["ready"], "failing", 123)
        self.assertEqual(supplier.call_count, 1)
        self.engine.dashboard = lambda: self.dashboard
        row = self.rows()[0]
        self.assertEqual(row["title"], "Old failing")
        self.assertEqual(row["revision"], old.notifications["phone"]["revision"])
