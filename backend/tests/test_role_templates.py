"""Role templates use the ordinary reviewed configuration save contract."""

import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from backend import server
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration.role_templates import RoleTemplateEditor, validate
from backend.configuration_store import FileSettings, FolderSettings
from backend.errors import ConfigError, OperationError


class RoleTemplates(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "config"
        self.folder.mkdir()
        self.source = self.folder / "00-system.yaml"
        self.source.write_text(
            "targets:\n  engine:\n    connection: docker_socket\n    socket: /tmp/no-socket\n    pages: [containers, images, networks, volumes]\n"
        )
        self.dashboard = server.load_dashboard(self.folder)
        self.editor = ConfigurationEditor(
            FolderSettings(self.folder, True),
            self.dashboard,
            ConfigurationHistory(self.root / "data"),
        )
        self.service = RoleTemplateEditor(self.editor)

    def body(self, **patch):
        return {
            "revision": self.editor.settings.read()["revision"],
            "template": "docker.observer",
            "id": "reader",
            "label": "Reader",
            "targets": ["engine"],
            "path": "20-roles.yaml",
            **patch,
        }

    def test_discovery_compatibility_review_save_and_independence(self):
        catalog = self.service.catalog()
        templates = {template["id"]: template for template in catalog["templates"]}
        self.assertIn("ssh.systemd_reader", templates)
        self.assertEqual(templates["ssh.systemd_reader"]["targets"], [])
        observer = next(t for t in catalog["templates"] if t["id"] == "docker.observer")
        self.assertEqual(observer["targets"][0]["id"], "engine")
        self.assertEqual(
            next(t for t in catalog["templates"] if t["id"] == "swarm.observer")[
                "targets"
            ],
            [],
        )
        result = self.service.draft(self.body())
        self.assertFalse((self.folder / "20-roles.yaml").exists())
        self.assertNotIn("reader", self.dashboard.policy.roles)
        self.editor.save({**result["draft"], "digest": result["review"]["digest"]})
        saved = yaml.safe_load((self.folder / "20-roles.yaml").read_text())
        self.assertEqual(saved["roles"]["reader"]["grants"][0]["targets"], ["engine"])
        original = deepcopy(saved)
        self.dashboard.registry.role_templates["docker.observer"]["operations"].append(
            "containers.stop"
        )
        self.assertEqual(
            yaml.safe_load((self.folder / "20-roles.yaml").read_text()), original
        )
        with self.assertRaises(OperationError):
            self.service.draft(self.body())

    def test_reserved_duplicate_incompatible_and_stale_requests(self):
        for patch in (
            {"id": "administrator"},
            {"targets": ["missing"]},
            {"targets": ["engine", "engine"]},
            {"revision": "stale"},
            {"template": "ssh.command_operator"},
            {"id": "*"},
            {"label": ""},
        ):
            with self.subTest(patch=patch), self.assertRaises(OperationError):
                self.service.draft(self.body(**patch))

    def test_single_file_preserves_unrelated_configuration(self):
        self.editor.settings = FileSettings(self.source, True)
        draft = self.service.draft(self.body())
        self.assertTrue(draft["draft"]["existing"])
        content = yaml.safe_load(draft["draft"]["yaml"])
        self.assertIn("engine", content["targets"])
        self.assertIn("reader", content["roles"])

    def test_template_schema_rejects_implicit_or_system_authority(self):
        for value in (
            {"label": "Bad", "operations": ["system.users.manage"]},
            {"label": "Bad", "operations": []},
            {"label": "Bad", "operations": ["x", "x"]},
            {"label": "Bad", "operations": ["x"], "targets": ["*"]},
        ):
            with self.assertRaises(ConfigError):
                validate(value, "fixture")
