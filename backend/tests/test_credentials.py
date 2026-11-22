"""Unified credential schema, connector use and reviewed profile editing."""

import base64
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend import server
from backend.adapters.http.adapter import prepare
from backend.configuration.credentials import CredentialEditor
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration_store import FolderSettings
from backend.credentials import Credentials
from backend.errors import ConfigError, OperationError
from backend.ssh_transport import ssh_arguments


class CredentialProfiles(unittest.TestCase):
    def test_inline_and_file_secrets_materialize_privately(self):
        with TemporaryDirectory() as directory:
            secret = Path(directory) / "password"
            secret.write_text("file-secret\n")
            credentials = Credentials(
                {
                    "inline": {
                        "type": "ssh",
                        "username": "root",
                        "private_key": {"value": "private key"},
                        "known_hosts": {"value": "host key"},
                    },
                    "mounted": {
                        "type": "basic",
                        "username": "user",
                        "password": {"file": str(secret)},
                    },
                }
            )
            self.assertEqual(credentials.secret("mounted", "password"), "file-secret")
            self.assertEqual(credentials.file("mounted", "password"), str(secret))
            path = Path(credentials.file("inline", "private_key"))
            self.assertEqual(path.read_text(), "private key\n")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(str(path), credentials.file("inline", "private_key"))

    def test_invalid_profiles_and_missing_references_are_rejected(self):
        cases = [
            {"type": "token", "token": {"file": "relative"}},
            {"type": "token", "token": {"value": "v", "file": "/tmp/v"}},
            {"type": "ssh", "username": "root"},
            {"type": "basic", "username": "u", "password": {"value": ""}},
            {"type": "token", "host": "bad/host", "token": {"value": "v"}},
        ]
        for profile in cases:
            with self.subTest(profile=profile), self.assertRaises(ConfigError):
                Credentials({"test": profile})
        with self.assertRaises(ConfigError):
            Credentials([])
        with self.assertRaises(ConfigError):
            Credentials().get("missing")

    def test_http_basic_bearer_and_host_restrictions(self):
        credentials = Credentials(
            {
                "token": {
                    "type": "token",
                    "host": "example.com",
                    "token": {"value": "secret"},
                },
                "basic": {
                    "type": "basic",
                    "username": "user",
                    "password": {"value": "pass"},
                },
            }
        )
        state = prepare(
            {
                "base_url": "https://example.com",
                "credential": "token",
                "_credentials": credentials,
            }
        )
        self.assertEqual(state.authorization, "Bearer secret")
        basic = prepare(
            {
                "base_url": "https://example.com",
                "credential": "basic",
                "_credentials": credentials,
            }
        )
        self.assertEqual(base64.b64decode(basic.authorization.split()[1]), b"user:pass")
        for url in ("http://example.com", "https://elsewhere.example"):
            with self.subTest(url=url), self.assertRaises(ConfigError):
                prepare(
                    {
                        "base_url": url,
                        "credential": "token",
                        "_credentials": credentials,
                    }
                )

    def test_ssh_inline_key_and_legacy_fields_rejected(self):
        credentials = Credentials(
            {
                "ssh": {
                    "type": "ssh",
                    "username": "operator",
                    "host": "server.example",
                    "private_key": {"value": "key"},
                    "known_hosts": {"value": "trusted host"},
                }
            }
        )
        settings = {
            "host": "server.example",
            "credential": "ssh",
            "_credentials": credentials,
        }
        args = ssh_arguments(settings)
        self.assertIn("operator", args)
        self.assertIn("StrictHostKeyChecking=yes", args)
        with self.assertRaises(ConfigError):
            ssh_arguments({**settings, "host": "elsewhere.example"})
        with self.assertRaises(ConfigError):
            ssh_arguments({**settings, "identity_file": "/tmp/key"})


class CredentialForms(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / "config"
        self.folder.mkdir()
        self.original = "targets:\n  host:\n    connection: docker_socket\n    socket: /tmp/docker.sock\n    features: [containers]\n"
        (self.folder / "00-system.yaml").write_text(self.original)
        self.settings = FolderSettings(self.folder, True)
        self.dashboard = server.load_dashboard(self.folder)
        self.editor = ConfigurationEditor(
            self.settings, self.dashboard, ConfigurationHistory(self.root / "data")
        )
        self.service = CredentialEditor(self.editor)
        self.profile = {
            "type": "token",
            "label": "Example API",
            "token": {"value": "fixture-only-token"},
        }

    def body(self, **patch):
        return {
            "revision": self.settings.read()["revision"],
            "id": "api",
            "create": True,
            "path": "15-credentials.yaml",
            "profile": self.profile,
            **patch,
        }

    def save(self, body):
        result = self.service.draft(body)
        return self.editor.save(
            {**result["draft"], "digest": result["review"]["digest"]}
        )

    def test_create_review_save_and_remove_share_revision_history(self):
        body = self.body()
        draft = self.service.draft(body)
        self.assertFalse((self.folder / "15-credentials.yaml").exists())
        self.assertEqual(
            next(
                s for s in draft["review"]["sections"] if s["section"] == "credentials"
            )["added"],
            ["api"],
        )
        self.save(body)
        catalog = self.service.catalog()
        self.assertEqual(catalog["credentials"][0]["profile"], self.profile)
        self.assertEqual(catalog["credentials"][0]["owners"], ["15-credentials.yaml"])
        self.save(self.body(create=False, remove=True))
        self.assertEqual(self.service.catalog()["credentials"], [])

    def test_used_credentials_cannot_be_removed_and_splits_are_blocked(self):
        self.save(self.body())
        (self.folder / "20-api.yaml").write_text(
            "targets:\n  api:\n    connection: http\n    base_url: https://example.com\n    credential: api\n    features: []\n"
        )
        self.assertEqual(
            self.service.catalog()["credentials"][0]["references"], ["Target api"]
        )
        with self.assertRaisesRegex(OperationError, "references"):
            self.service.draft(self.body(create=False, remove=True))
        (self.folder / "30-label.yaml").write_text(
            "credentials:\n  api:\n    label: Other label\n"
        )
        with self.assertRaisesRegex(OperationError, "multiple"):
            self.service.draft(self.body(create=False))

    def test_stale_and_invalid_profiles_do_not_write(self):
        for body in (
            self.body(revision="old"),
            self.body(profile={"type": "unknown"}),
            self.body(id="../bad"),
        ):
            with self.subTest(body=body), self.assertRaises(OperationError):
                self.service.draft(body)
        self.assertEqual(
            list(self.folder.glob("*.yaml")), [self.folder / "00-system.yaml"]
        )
