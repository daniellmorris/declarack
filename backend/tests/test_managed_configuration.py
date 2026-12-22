"""Configuration authority, restart behavior, and recoverable write-back."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

from backend import server
from backend.configuration.editor import ConfigurationEditor, activation_preview
from backend.configuration.history import ConfigurationHistory
from backend.configuration.managed import DatabaseSettings
from backend.configuration.notifications import NotificationEditor
from backend.configuration_store import FileSettings, FolderSettings
from backend.errors import ConfigError, OperationError
from backend.storage import Storage


class ManagedConfiguration(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / "config"
        self.folder.mkdir()
        self.path = self.folder / "00-system.yaml"
        self.original = "# Preserve this comment\ntargets:\n  host:\n    connection: docker_socket\n    socket: /tmp/docker.sock\n    pages: [containers]\n"
        self.path.write_text(self.original)
        self.dashboard = server.load_dashboard(self.folder)
        self.storage = Storage(self.root / "data")
        self.addCleanup(self.storage.engine.dispose)

    def settings(self, **options):
        return DatabaseSettings(
            FolderSettings(self.folder, True),
            self.storage,
            self.dashboard.registry,
            **options,
        )

    def edit(self, settings, content=None, name="00-system.yaml", existing=True):
        body = {
            "path": name,
            "existing": existing,
            "revision": settings.read()["revision"],
            "yaml": content
            or self.original + "environments:\n  root:\n    label: Platform\n",
        }
        editor = ConfigurationEditor(
            settings, self.dashboard, ConfigurationHistory(self.root / "history")
        )
        review = editor.review(body)
        result = editor.save({**body, "digest": review["digest"]})
        return result

    def test_destination_routing_saves_multiple_source_documents_in_one_pending_revision(
        self,
    ):
        fixtures = {
            "10-destinations.yaml": """notifications:
  email: {label: Email, provider: apprise, url: {value: 'json://127.0.0.1/email'}}
  chat: {label: Chat, provider: apprise, url: {value: 'json://127.0.0.1/chat'}}
""",
            "15-placeholder.yaml": "checks:\n  alpha: null\n  beta: null\n",
            "20-health.yaml": "checks:\n  alpha: {target: host, title: Alpha, every: 1m}\n",
            "30-health.yaml": "checks:\n  beta: {target: host, title: Beta, every: 1m}\n",
            "40-override.yaml": "checks:\n  alpha: {notify: [email]}\n",
        }
        for path, content in fixtures.items():
            (self.folder / path).write_text(content)
        settings = self.settings(write_back=True)
        active = settings.active()
        editor = ConfigurationEditor(
            settings, self.dashboard, ConfigurationHistory(self.root / "history")
        )
        routing = NotificationEditor(editor)
        body = {
            "revision": active["revision"],
            "destination": "chat",
            "checks": ["alpha", "beta"],
        }
        review = routing.destination_routing(body)
        self.assertEqual(
            [entry["path"] for entry in review["source_diffs"]],
            ["30-health.yaml", "40-override.yaml"],
        )
        self.assertEqual(review["sections"][0]["changed"], ["alpha", "beta"])
        self.assertEqual(settings.read()["revision"], active["revision"])
        with self.assertRaisesRegex(OperationError, "Review these routing changes"):
            routing.destination_routing(
                {**body, "checks": ["beta"], "digest": review["digest"]}, save=True
            )
        self.assertEqual(settings.read()["revision"], active["revision"])

        saved = routing.destination_routing(
            {**body, "digest": review["digest"]}, save=True
        )
        self.assertEqual(
            saved["config"]["checks"]["alpha"]["notify"], ["email", "chat"]
        )
        self.assertEqual(saved["config"]["checks"]["beta"]["notify"], ["chat"])
        self.assertEqual(settings.active()["revision"], active["revision"])
        self.assertEqual(
            {file["path"]: file["yaml"] for file in saved["files"]}["20-health.yaml"],
            fixtures["20-health.yaml"],
        )
        for path, content in fixtures.items():
            self.assertEqual((self.folder / path).read_text(), content)
        with self.assertRaisesRegex(OperationError, "Configuration changed"):
            routing.destination_routing({**body, "digest": review["digest"]}, save=True)
        with self.assertRaisesRegex(OperationError, "already use"):
            routing.destination_routing({**body, "revision": saved["revision"]})
        settings.activate(saved["revision"])
        self.assertEqual(settings.active()["revision"], saved["revision"])
        self.assertEqual(
            (self.folder / "20-health.yaml").read_text(), fixtures["20-health.yaml"]
        )
        self.assertEqual(
            yaml.safe_load((self.folder / "40-override.yaml").read_text())["checks"][
                "alpha"
            ]["notify"],
            ["email", "chat"],
        )

    def test_initial_import_then_database_survives_missing_files_and_pending_save(self):
        settings = self.settings()
        initial = settings.read()["revision"]
        self.assertIn("# Preserve", settings.read()["files"][0]["yaml"])
        self.edit(settings)
        self.assertEqual(self.path.read_text(), self.original)
        self.assertTrue(settings.read()["pending_activation"])
        self.assertEqual(settings.active()["revision"], initial)
        self.path.unlink()
        restarted = self.settings()
        self.assertEqual(restarted.active()["revision"], initial)
        restarted.activate(restarted.read()["revision"])
        self.assertEqual(
            self.settings().active()["config"]["environments"]["root"]["label"],
            "Platform",
        )

    def test_activation_preview_compares_the_saved_revision_to_the_active_one(self):
        settings = self.settings()
        active = settings.active()["revision"]
        first = self.edit(settings)["revision"]
        saved = self.edit(
            settings,
            "roles:\n  observer:\n    label: Observer\n    grants:\n"
            "    - targets: [host]\n      operations: [containers.list]\n",
            name="20-roles.yaml",
            existing=False,
        )["revision"]

        result = activation_preview(settings, saved)
        self.assertEqual(result["active_revision"], active)
        self.assertEqual(result["saved_revision"], saved)
        self.assertGreater(result["saved_at"], 0)
        self.assertEqual(
            {section["section"]: section["added"] for section in result["sections"]},
            {"environments": ["root"], "roles": ["observer"]},
        )
        self.assertEqual(result["documents"]["added"], ["20-roles.yaml"])
        self.assertEqual(result["documents"]["changed"], ["00-system.yaml"])
        self.assertNotIn("effective_diff", result)
        diff = activation_preview(settings, saved, include_diff=True)["effective_diff"][
            "text"
        ]
        self.assertIn("--- Active configuration\n+++ Saved configuration", diff)
        self.assertIn("+  observer:", diff)
        self.assertEqual(settings.active()["revision"], active)
        with self.assertRaisesRegex(OperationError, "Refresh the saved revision"):
            activation_preview(settings, first)
        settings.activate(saved)
        self.assertEqual(activation_preview(settings, saved)["sections"], [])

    def test_activation_preview_reports_source_only_changes_separately(self):
        settings = self.settings()
        saved = self.edit(settings, self.original + "# Formatting note\n")["revision"]
        result = activation_preview(settings, saved, include_diff=True)
        self.assertEqual(result["sections"], [])
        self.assertEqual(result["documents"]["changed"], ["00-system.yaml"])
        self.assertEqual(result["effective_diff"]["text"], "")
        self.assertIn("+# Formatting note", result["source_diff"]["text"])

    def test_force_load_replaces_gui_changes_and_invalid_import_retains_active(self):
        settings = self.settings()
        self.edit(settings)
        settings.activate(settings.read()["revision"])
        self.assertIn("environments", settings.active()["config"])
        self.assertNotIn("environments", self.settings(force=True).active()["config"])
        before = settings.active()["revision"]
        self.path.write_text("targets: []")
        with self.assertRaises((ConfigError, OperationError)):
            self.settings(force=True)
        self.assertEqual(self.settings().active()["revision"], before)

    def test_force_unchanged_source_does_not_duplicate_history(self):
        settings = self.settings()
        history = ConfigurationHistory(self.storage.directory)
        before = history.list(settings)
        self.settings(force=True)
        self.assertEqual(history.list(settings), before)

    def test_writeback_updates_file_only_during_activation(self):
        settings = self.settings(write_back=True)
        self.edit(settings)
        self.assertEqual(self.path.read_text(), self.original)
        settings.activate(settings.read()["revision"])
        self.assertIn("Platform", self.path.read_text())
        self.assertFalse(settings.read()["pending_activation"])
        self.assertFalse(settings.read()["writeback_pending"])
        self.settings(write_back=True, force=True)

    def test_external_changes_block_writeback_without_activation(self):
        settings = self.settings(write_back=True)
        before = settings.active()["revision"]
        self.edit(settings)
        self.path.write_text(self.original + "# external\n")
        with self.assertRaisesRegex(OperationError, "externally"):
            settings.activate(settings.read()["revision"])
        self.assertEqual(settings.active()["revision"], before)
        self.assertIn("# external", self.path.read_text())

    def test_interrupted_multifile_writeback_recovers_before_boot(self):
        settings = self.settings(write_back=True)
        self.edit(settings)
        self.edit(
            settings,
            "environments:\n  local:\n    targets: [host]\n",
            "10-groups.yaml",
            False,
        )
        initial = settings.active()["revision"]
        import backend.configuration.writeback as module

        replace = module.os.replace
        count = 0

        def interrupted(*args, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError("simulated interruption")
            return replace(*args, **kwargs)

        with (
            patch.object(module.os, "replace", side_effect=interrupted),
            self.assertRaises(OperationError),
        ):
            settings.activate(settings.read()["revision"])
        self.assertEqual(settings.active()["revision"], initial)
        self.assertTrue(settings.read()["writeback_pending"])
        restarted = self.settings(write_back=True)
        self.assertFalse(restarted.read()["pending_activation"])
        self.assertEqual(
            yaml.safe_load((self.folder / "10-groups.yaml").read_text())[
                "environments"
            ]["local"]["targets"],
            ["host"],
        )

    def test_failed_writeback_with_external_edit_refuses_recovery(self):
        settings = self.settings(write_back=True)
        self.edit(settings)
        with (
            patch(
                "backend.configuration.writeback.recover",
                side_effect=OperationError("interrupted"),
            ),
            self.assertRaises(OperationError),
        ):
            settings.activate(settings.read()["revision"])
        self.path.write_text(self.original + "# external after interruption\n")
        with self.assertRaisesRegex(OperationError, "external"):
            self.settings(write_back=True)
        self.assertTrue(settings.read()["writeback_pending"])
        with self.assertRaisesRegex(OperationError, "recovery"):
            settings.review_import(settings.read()["revision"], self.dashboard)

    def test_import_review_is_read_only_and_checks_both_revisions(self):
        settings = self.settings()
        before = settings.read()["revision"]
        self.path.write_text(
            self.original + "environments:\n  root:\n    label: From files\n"
        )
        review, _ = settings.review_import(before, self.dashboard)
        self.assertTrue(review["changed"])
        self.assertEqual(settings.active()["revision"], before)
        self.path.write_text(self.path.read_text() + "# changed after review\n")
        with self.assertRaises(OperationError):
            settings.import_source(
                expected_revision=before,
                expected_source_revision=review["source_revision"],
            )
        self.assertEqual(settings.active()["revision"], before)

    def test_read_only_single_file_and_virtual_path_checks(self):
        settings = DatabaseSettings(
            FileSettings(self.path),
            self.storage,
            self.dashboard.registry,
            editable=False,
        )
        self.assertFalse(settings.read()["editable"])
        with self.assertRaises(OperationError):
            settings.write(self.original, settings.read()["revision"], self.dashboard)
        for path in ("../escape.yaml", "/tmp/escape.yaml", ".hidden.yaml"):
            with self.assertRaises(OperationError):
                self.settings().new_path(path)

    def test_single_file_save_and_activation(self):
        settings = DatabaseSettings(
            FileSettings(self.path), self.storage, self.dashboard.registry
        )
        self.edit(settings)
        self.assertFalse(settings.read()["directory"])
        settings.activate(settings.read()["revision"])
        self.assertEqual(
            settings.active()["config"]["environments"]["root"]["label"], "Platform"
        )

    def test_http_uses_database_revision_for_activation_and_exports_documents(self):
        settings = self.settings()
        self.edit(settings)
        with patch.multiple(
            server,
            SETTINGS=settings,
            DASHBOARD=self.dashboard,
            DATA=self.storage.directory,
            DEMO=True,
        ):
            client = server.app.test_client()
            headers = {"X-Declarack-Action": "1"}
            exported = client.get("/api/v1/settings/export")
            self.assertEqual(exported.status_code, 200)
            self.assertIn("Platform", exported.json["files"][0]["yaml"])
            response = client.post(
                "/api/v1/settings/reload",
                json={"revision": settings.read()["revision"]},
                headers=headers,
            )
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(server.DASHBOARD.environments[0]["label"], "Platform")
            self.assertEqual(self.path.read_text(), self.original)

    def test_bad_flags_fail_bootstrap(self):
        with (
            patch.dict("os.environ", {"DECLARACK_CONFIG_FORCE_LOAD": "maybe"}),
            self.assertRaises(ConfigError),
        ):
            server.initialize_configuration(self.folder)

    def test_revision_storage_is_bounded_and_retains_active_and_source(self):
        settings = self.settings()
        original = settings.active()["revision"]
        for index in range(25):
            settings.update(
                "00-system.yaml",
                self.original + f"# revision {index}\n",
                settings.read()["revision"],
                self.dashboard,
            )
        revisions = [
            row
            for row in settings.documents.list()
            if row["name"].startswith("revision/")
        ]
        self.assertLessEqual(len(revisions), 22)
        self.assertEqual(settings.active()["revision"], original)

    def test_remote_publication_retains_provider_workflow(self):
        from unittest.mock import Mock

        from backend.configuration_store import GitHubSettings

        source = GitHubSettings(
            self.path, "example/config", "main", "config.yaml", "test-token"
        )
        source.read = Mock(
            return_value={"yaml": self.original, "revision": "remote-v1"}
        )
        source.write = Mock(
            return_value=(
                self.dashboard,
                {"message": "PR created", "url": "https://example.invalid/pr/1"},
            )
        )
        settings = DatabaseSettings(source, self.storage, self.dashboard.registry)
        self.edit(settings)
        result = settings.publish(settings.read()["revision"], self.dashboard)
        self.assertEqual(result["message"], "PR created")
        self.assertEqual(source.write.call_args.args[1], "remote-v1")
        with self.assertRaises(ConfigError):
            DatabaseSettings(
                source, self.storage, self.dashboard.registry, write_back=True
            )

    def test_import_http_requires_review_and_activates_exact_source(self):
        settings = self.settings()
        initial = settings.read()["revision"]
        self.path.write_text(
            self.original + "environments:\n  root:\n    label: From file import\n"
        )
        with patch.multiple(
            server,
            SETTINGS=settings,
            DASHBOARD=self.dashboard,
            DATA=self.storage.directory,
            DEMO=True,
        ):
            client = server.app.test_client()
            headers = {"X-Declarack-Action": "1"}
            body = {"revision": initial}
            review = client.post(
                "/api/v1/settings/import/review", json=body, headers=headers
            )
            self.assertEqual(review.status_code, 200, review.json)
            rejected = client.post(
                "/api/v1/settings/import/activate",
                json={**body, "digest": "wrong"},
                headers=headers,
            )
            self.assertEqual(rejected.status_code, 409)
            self.assertEqual(settings.active()["revision"], initial)
            accepted = client.post(
                "/api/v1/settings/import/activate",
                json={**body, "digest": review.json["digest"]},
                headers=headers,
            )
            self.assertEqual(accepted.status_code, 200, accepted.json)
            self.assertEqual(
                server.DASHBOARD.environments[0]["label"], "From file import"
            )

    def test_original_yaml_text_near_limit_survives_database_storage(self):
        content = self.original + "#" + ("\t" * 1000000) + "\n"
        self.path.write_text(content)
        settings = self.settings()
        self.assertEqual(settings.read()["files"][0]["yaml"], content)
        self.assertEqual(self.settings().active()["files"][0]["yaml"], content)

    def test_source_layout_is_part_of_revision_identity(self):
        folder = self.settings()
        before = folder.active()["revision"]
        single = DatabaseSettings(
            FileSettings(self.path), self.storage, self.dashboard.registry, force=True
        )
        self.assertNotEqual(single.active()["revision"], before)
        self.assertFalse(single.read()["directory"])
        self.assertFalse(single.creatable)

    def test_background_writers_do_not_break_configuration_storage(self):
        import time
        from concurrent.futures import ThreadPoolExecutor

        from sqlalchemy import select, update

        from backend.storage.schema import documents

        store = self.storage.documents("test.concurrent")
        store.put("counter", b"0")

        def increment(_):
            with self.storage.transaction() as connection:
                row = (
                    connection.execute(
                        select(documents)
                        .where(documents.c.namespace == "test.concurrent")
                        .with_for_update()
                    )
                    .mappings()
                    .one()
                )
                time.sleep(0.005)
                connection.execute(
                    update(documents)
                    .where(documents.c.namespace == "test.concurrent")
                    .values(content=str(int(bytes(row["content"])) + 1).encode())
                )

        with ThreadPoolExecutor(max_workers=6) as workers:
            list(workers.map(increment, range(24)))
        self.assertEqual(bytes(store.get("counter")["content"]), b"24")


@unittest.skipUnless(
    os.environ.get("DECLARACK_TEST_POSTGRES_URL"),
    "Set dedicated disposable PostgreSQL test URL.",
)
class PostgreSQLManagedConfiguration(ManagedConfiguration):
    def setUp(self):
        super().setUp()
        from sqlalchemy import delete

        from backend.storage.schema import documents, snapshots

        self.storage = Storage(
            self.root / "pg-data", url=os.environ["DECLARACK_TEST_POSTGRES_URL"]
        )
        self.addCleanup(self.storage.engine.dispose)
        with self.storage.engine.begin() as connection:
            connection.execute(delete(documents))
            connection.execute(delete(snapshots))
