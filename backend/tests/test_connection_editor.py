import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from backend import server
from backend.configuration.connections import ConnectionEditor
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration_store import FolderSettings
from backend.errors import OperationError


class ConnectionEditing(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "config"
        self.folder.mkdir()
        self.base = self.folder / "00-targets.yaml"
        self.override = self.folder / "90-network.yaml"
        self.base.write_text("""
targets:
  engine:
    connection: docker_socket
    socket: /tmp/old.sock
    pages: [containers]
  other:
    connection: docker_socket
    socket: /tmp/untouched.sock
    pages: [images]
""")
        self.settings = FolderSettings(self.folder, True)

    def editor(self, target="engine", settings=None):
        active = server.load_dashboard(self.folder)
        service = ConfigurationEditor(
            settings or self.settings, active, ConfigurationHistory(self.root / "data")
        )
        return ConnectionEditor(service, target)

    def draft(self, editor, path, values):
        return editor.draft({"revision": editor.catalog()["revision"], "path": path, "values": values})

    def test_socket_edit_uses_shared_review_and_preserves_other_values(self):
        editor = self.editor()
        original = self.base.read_text()
        result = self.draft(editor, self.base.name, {"socket": "/tmp/new.sock"})
        draft = result["draft"]
        self.assertEqual(self.base.read_text(), original)
        self.assertEqual(yaml.safe_load(draft["yaml"])["targets"]["engine"]["pages"], ["containers"])
        self.assertEqual(yaml.safe_load(draft["yaml"])["targets"]["other"]["socket"], "/tmp/untouched.sock")
        editor.editor.save({**draft, "digest": result["review"]["digest"]})
        self.assertEqual(editor.editor.dashboard.targets["engine"][0]["socket"], "/tmp/old.sock")
        self.assertEqual(server.load_dashboard(self.folder).targets["engine"][0]["socket"], "/tmp/new.sock")
        with self.assertRaisesRegex(OperationError, "Configuration changed"):
            editor.draft({"revision": draft["revision"], "path": self.base.name, "values": {"socket": "/tmp/stale.sock"}})

    def test_nested_ssh_field_comes_from_its_effective_document(self):
        key, hosts = self.root / "key", self.root / "known_hosts"
        key.touch()
        hosts.touch()
        self.base.write_text(yaml.safe_dump({
            "targets": {"engine": {
                "connection": "docker_socket", "swarm": True, "pages": ["services"],
                "ssh_tunnel": {"host": "manager.example.test", "port": 2222, "credential": "manager"},
            }},
            "credentials": {"manager": {
                "type": "ssh", "username": "root", "private_key": {"file": str(key)},
                "known_hosts": {"file": str(hosts)},
            }},
        }))
        self.override.write_text("targets:\n  engine:\n    ssh_tunnel:\n      host: primary.example.test\n")
        editor = self.editor()
        fields = {field["key"]: field for field in editor.catalog()["fields"]}
        self.assertEqual(fields["host"]["source"], self.override.name)
        self.assertEqual(fields["port"]["source"], self.base.name)
        self.assertEqual(fields["ssh_credential"]["choices"], {"manager": "manager"})
        with self.assertRaisesRegex(OperationError, "document that supplies"):
            self.draft(editor, self.base.name, {"host": "secondary.example.test"})
        result = self.draft(editor, self.override.name, {"host": "secondary.example.test"})
        self.assertEqual(yaml.safe_load(result["draft"]["yaml"])["targets"]["engine"]["ssh_tunnel"],
                         {"host": "secondary.example.test"})
        self.assertEqual(editor.candidate(result["review"]).targets["engine"][0]["ssh_tunnel"]["port"], 2222)

    def test_noneditable_document_and_unknown_field_are_rejected(self):
        read_only = self.editor(settings=FolderSettings(self.folder, False))
        self.assertFalse(read_only.catalog()["editable"])
        with self.assertRaisesRegex(OperationError, "editing is disabled"):
            self.draft(read_only, self.base.name, {"socket": "/tmp/new.sock"})
        with self.assertRaisesRegex(OperationError, "document that supplies"):
            self.draft(self.editor(), self.base.name, {"pages": []})
