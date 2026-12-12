"""Provider setup forms build validated URL profiles without delivering messages."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import jsonata
import yaml

from backend import server
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration.notification_setup import NotificationSetup
from backend.configuration.notifications import NotificationEditor
from backend.configuration_store import FolderSettings
from backend.errors import OperationError


class NotificationSetupForms(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "config"
        self.config.mkdir()
        (self.config / "00-base.yaml").write_text("targets: {}\n")
        self.settings = FolderSettings(self.config, True)
        self.dashboard = server.load_dashboard(self.config)
        self.editor = ConfigurationEditor(
            self.settings, self.dashboard, ConfigurationHistory(self.root / "data")
        )
        self.service = NotificationSetup(self.editor)

    def test_catalog_and_provider_forms_round_trip_validated_profiles(self):
        catalog = self.service.catalog()
        choices = catalog["form"]["fields"][0]["choices"]
        self.assertIn("apprise-slack", choices)
        samples = {
            "apprise-slack": {
                "token_a": "T12345678",
                "token_b": "B12345678",
                "token_c": "abcdefghijklmnopqrstuvwxyz",
            },
            "apprise-discord": {
                "webhook_id": "123456789012345678",
                "webhook_token": "a" * 68,
            },
            "apprise-telegram": {
                "bot_token": "123456789:" + "a" * 35,
                "chat_id": "-123456789",
            },
            "apprise-email": {
                "host": "smtp.example.com",
                "port": 587,
                "mode": "starttls",
                "username": "user@example.com",
                "password": "p@ss:/?#",
                "sender": "from@example.com",
                "recipient": "to@example.com",
            },
            "apprise-ntfy": {"host": "ntfy.sh", "topic": "my-secret-topic"},
            "apprise-url": {"service_url": "jsons://example.com/notify"},
            "apprise-file": {"secret_path": "/run/secrets/alerts"},
        }
        for template, values in samples.items():
            with self.subTest(template=template):
                result = self.service.form(
                    {"template": template, "revision": catalog["entry"]["revision"]}
                )
                action = next(
                    item
                    for item in result["form"]["actions"]
                    if item["operation"] == "review"
                )
                profile = jsonata.Jsonata(action["map"]["profile"]).evaluate(
                    {"form": {**values, "label": "Test destination", "enabled": True}}
                )
                body = {
                    "revision": catalog["entry"]["revision"],
                    "id": "test",
                    "create": True,
                    "path": "45-notifications.yaml",
                    "profile": profile,
                }
                draft = NotificationEditor(self.editor).draft(body)
                self.assertEqual(
                    yaml.safe_load(draft["draft"]["yaml"])["notifications"]["test"],
                    profile,
                )
        self.assertFalse((self.config / "45-notifications.yaml").exists())
        self.assertFalse(self.editor.history.list(self.settings))

    def test_stale_catalog_and_unknown_template_rejected(self):
        with self.assertRaises(OperationError):
            self.service.form({"template": "apprise-slack", "revision": "stale"})
        with self.assertRaises(OperationError):
            self.service.form(
                {"template": "unknown", "revision": self.settings.read()["revision"]}
            )
