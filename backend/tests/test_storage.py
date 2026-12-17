"""Exercise identical repository behavior against SQLite and a dedicated PostgreSQL test database."""

import json
import os
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from sqlalchemy import delete, insert, select

from backend.adapters.docker.compose import Compose
from backend.adapters.swarm.source_store import StackSources
from backend.checks import CheckEngine
from backend.configuration.history import ConfigurationHistory
from backend.configuration_store import FileSettings
from backend.errors import OperationError
from backend.operation_runs import RunStore, Step
from backend.storage import Storage, configured_url
from backend.storage.schema import check_history, checks, metadata, runs
from backend.storage.transfer import import_legacy, transfer

POSTGRES = os.environ.get("DECLARACK_TEST_POSTGRES_URL")


class PortableStores(unittest.TestCase):
    url = None

    def test_concurrent_check_results_keep_independent_counters_and_history(self):
        barrier = threading.Barrier(4)
        definitions = {
            key: {'id': key, 'title': key, 'target': key, 'operation': None,
                  'inputs': {}, 'healthy': 'true', 'every': 60, 'enabled': True,
                  'failure_threshold': 1, 'recovery_threshold': 1, 'revision': key}
            for key in ('one', 'two', 'three', 'four')
        }
        def probe(target):barrier.wait(timeout=5)
        dashboard = SimpleNamespace(checks=definitions, probe=probe)
        engine = CheckEngine(self.storage, lambda: dashboard, max_workers=4)
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(engine.run, key) for key in definitions]
            for future in futures:future.result(timeout=10)
        for key in definitions:
            detail = engine.status(key)
            self.assertEqual(detail['check']['state'], 'healthy')
            self.assertEqual(detail['check']['successes'], 1)
            self.assertEqual(detail['check']['failures'], 0)
            self.assertEqual(len(detail['history']), 1)

    def test_notification_outbox_is_atomic_persistent_and_shared(self):
        from backend.errors import OperationError
        from backend.notifications import NotificationEngine
        from backend.storage.schema import notifications

        provider = SimpleNamespace(send=lambda *args: True)
        dashboard = SimpleNamespace(
            notifications={"phone": {"label": "Phone", "enabled": True, "provider": "test",
                                     "revision": "one", "url": {"value": "hidden"}}},
            registry=SimpleNamespace(notification_providers={"test": provider}))
        engine = NotificationEngine(self.storage, lambda: dashboard)
        with self.assertRaises(RuntimeError):
            with engine.transaction() as db:
                engine.enqueue(db, "phone", "test", "title", "body")
                raise RuntimeError("rollback")
        self.assertEqual(engine.status()["deliveries"], [])
        with ThreadPoolExecutor(max_workers=4) as pool:
            identifiers = list(pool.map(lambda _: engine.test("phone")["id"], range(8)))
        self.assertEqual(len(set(identifiers)), 8)
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims = list(pool.map(lambda _: engine.claim(), range(8)))
        self.assertEqual({row["id"] for row in claims}, set(identifiers))
        self.assertIsNone(engine.claim())
        for row in claims: engine.deliver(row)
        replacement = NotificationEngine(self.storage, lambda: dashboard)
        self.assertEqual(len(replacement.status()["deliveries"]), 8)
        self.assertTrue(all(row["status"] == "sent" for row in replacement.status()["deliveries"]))
        with replacement.transaction() as db:
            self.assertEqual(len(db.execute(select(notifications)).all()), 8)
        with patch("backend.notifications.PENDING_LIMIT", 1):
            replacement.test("phone")
            with self.assertRaises(OperationError): replacement.test("phone")

    def test_notification_templates_persist_rendered_messages(self):
        from backend.notification_templates import DEFAULTS
        from backend.notifications import NotificationEngine
        sent = []
        dashboard = SimpleNamespace(
            notifications={"phone": {"label": "Phone", "enabled": True, "provider": "test",
                "revision": "one", "url": {"value": "hidden"}}},
            notification_defaults={**DEFAULTS, "body": "{target_label}: {failure_count} failures in {duration_ms}ms"},
            targets={"host": ({"label": "Host"}, {}, {}, {})}, checks={"ready": {"notify": ["phone"]}},
            registry=SimpleNamespace(notification_providers={"test": SimpleNamespace(send=lambda *args: sent.append(args) or True)}))
        engine = NotificationEngine(self.storage, lambda: dashboard)
        check={"id": "ready", "title": "Readiness", "target": "host", "revision": "one", "notify": ["phone"],
               "notification_template": {"title": "{check_title}: {event}"}}
        dashboard.checks["ready"] = check
        with engine.transaction() as db:engine.enqueue_transition(db, check, "failing", 123, 17, 3, 0)
        dashboard.notification_defaults["body"] = "Changed"
        replacement=NotificationEngine(self.storage, lambda: dashboard)
        replacement.deliver(replacement.claim())
        self.assertEqual(sent[0][1:3], ("Readiness: failing", "Host: 3 failures in 17ms"))
        self.assertEqual(replacement.status()["deliveries"][0]["body"], "Host: 3 failures in 17ms")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.storage = Storage(self.root, self.url)
        self.addCleanup(self.storage.engine.dispose)
        # A supplied PostgreSQL URL must point at a disposable, dedicated test DB.
        with self.storage.engine.begin() as db:
            for table in reversed(metadata.sorted_tables):
                db.execute(delete(table))

    def test_mcp_tokens_persist_hashed_scoped_and_revoke_with_accounts(self):
        from backend.auth.mcp_tokens import NAMESPACE, Tokens
        from backend.auth.store import Accounts, token_hash

        accounts = Accounts(self.storage)
        accounts.bootstrap(lambda: ("mcp-admin", "disposable-mcp-password"))
        login = accounts.login("mcp-admin", "disposable-mcp-password", "127.0.0.1")
        principal = {"id": login["user"]["id"], "session_hash": token_hash(login["token"])}
        tokens = Tokens(accounts)
        value = tokens.create(principal, {"name": "Fixture", "scopes": ["read", "configure"]})
        owner, user, scopes, grants = Tokens(Accounts(self.storage)).authenticate(value["token"])
        self.assertEqual(owner["id"], login["user"]["id"])
        self.assertEqual(user["username"], "mcp-admin")
        self.assertEqual(scopes, ["configure", "read"])
        self.assertEqual(grants, {})
        workload = tokens.create(
            principal,
            {"name": "Workloads", "scopes": ["workload_read"], "targets": ["staging"]},
            {"staging": "fingerprint"},
        )
        _, _, scopes, grants = Tokens(Accounts(self.storage)).authenticate(workload["token"])
        self.assertEqual(scopes, ["workload_read"])
        self.assertEqual(grants, {"staging": "fingerprint"})
        self.assertEqual(workload["targets"], ["staging"])
        record = self.storage.documents(NAMESPACE, owner["id"]).get(value["id"])
        self.assertNotIn(value["token"].encode(), bytes(record["content"]))
        tokens.revoke(principal, value["id"])
        with self.assertRaises(OperationError):tokens.authenticate(value["token"])
        value = tokens.create(principal, {"name": "Recovery fixture", "scopes": ["read"]})
        accounts.recover("mcp-admin", "replacement-fixture-password")
        with self.assertRaises(OperationError):tokens.authenticate(value["token"])
        self.assertEqual(self.storage.documents(NAMESPACE, owner["id"]).list(), [])

    def test_documents_compare_and_swap_transactions_and_namespaces(self):
        docs = self.storage.documents("custom.adapter", "target-a")
        revision = docs.put_json("source", {"value": 1}, expected_revision=None)
        with self.assertRaises(OperationError):
            docs.put_json("source", {"value": 2}, expected_revision="stale")
        self.assertEqual(docs.get_json("source"), {"value": 1})
        docs.put_json("source", {"value": 2}, expected_revision=revision)
        self.assertIsNone(
            self.storage.documents("custom.adapter", "target-b").get("source")
        )
        self.assertIsNone(
            self.storage.documents("different.adapter", "target-a").get("source")
        )
        with self.assertRaises(RuntimeError):
            with self.storage.engine.begin() as db:
                docs.put("rolled-back", b"data", connection=db)
                raise RuntimeError("rollback")
        self.assertIsNone(docs.get("rolled-back"))
        with self.assertRaises(OperationError):
            docs.put("huge", b"x" * (2 * 1024 * 1024 + 1))

    def test_adapter_sources_and_encrypted_credential_survive_new_instances(self):
        target = {"_storage": "production"}
        repository = StackSources(self.storage, target)
        token = repository.cipher().encrypt(b"legacy-token")
        source = {
            "type": "git",
            "git_url": "https://git.example.com/repo",
            "ref": "main",
            "git_path": "compose.yaml",
            "credential": "mounted-token",
        }
        repository.save("web", source, token)
        repository.deployed("web", "a" * 40)
        restored = StackSources(self.storage, target)
        self.assertEqual(
            restored.cipher().decrypt(restored.records("web")[1]), b"legacy-token"
        )
        self.assertEqual(json.loads(restored.records("web")[0]), source)
        self.assertEqual(restored.records()[0][3], "a" * 40)
        self.assertEqual(
            StackSources(self.storage, {"_storage": "staging"}).records(), []
        )
        self.assertEqual(
            restored.sources.get_json("web")["source"]["credential"], "mounted-token"
        )

    def test_compose_source_is_reconstructed_from_database(self):
        workflow = Compose(
            {"storage": lambda: self.storage, "docker_request": lambda *a, **k: []}
        )
        target = {"socket": "/tmp/mock.sock", "_storage": "one"}
        content = "services:\n  app:\n    image: alpine\n"
        with patch.dict(os.environ, {"DECLARACK_DATA": str(self.root)}):
            workflow.execute(
                target, "save", {"name": "app", "type": "inline", "yaml": content}
            )
            path = workflow.location(target, "app", workflow.source(target, "app"))
            path.unlink()
            self.assertEqual(
                workflow.location(
                    target, "app", workflow.source(target, "app")
                ).read_text(),
                content,
            )
            self.assertNotIn(
                "source.json", [item.name for item in path.parent.iterdir()]
            )
            self.assertEqual(
                Compose({"storage": lambda: self.storage}).source(target, "app")[
                    "yaml"
                ],
                content,
            )

    def test_check_state_pause_thresholds_retention_and_reconnect(self):
        definition = {
            "id": "probe",
            "title": "Probe",
            "target": "one",
            "operation": None,
            "inputs": {},
            "healthy": "true",
            "every": 60,
            "enabled": True,
            "failure_threshold": 1,
            "recovery_threshold": 1,
            "revision": "a" * 64,
        }
        dashboard = SimpleNamespace(
            checks={"probe": definition}, probe=lambda target: None
        )
        engine = CheckEngine(self.storage, lambda: dashboard)
        engine.run("probe")
        self.assertEqual(engine.status("probe")["check"]["state"], "healthy")
        engine.pause("probe", True)
        self.assertEqual(
            CheckEngine(self.storage, lambda: dashboard).status("probe")["check"][
                "state"
            ],
            "paused",
        )
        engine.pause("probe", False)
        for _ in range(101):
            engine.run("probe")
        self.assertEqual(len(engine.status("probe")["history"]), 100)

        def fail(target):
            raise OperationError("offline")

        dashboard.probe = fail
        engine.run("probe")
        self.assertEqual(engine.status("probe")["check"]["state"], "failing")

    def test_operation_runs_and_orphaned_state_are_portable(self):
        import time

        store = RunStore(self.storage)
        result = store.start(
            target="one",
            resource="example",
            steps=[Step("one", "One", lambda ctx: {"ok": True})],
            result=lambda ctx: ctx["one"],
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            record = store.get(result["run_id"])
            if record["status"] == "completed":
                break
            time.sleep(0.01)
        self.assertEqual(record["result"], {"ok": True})
        with store.db() as db:
            db.execute(
                insert(runs).values(
                    id="orphan",
                    target="one",
                    resource="orphan",
                    status="running",
                    started=1,
                    metadata="{}",
                    steps="[]",
                    recovery="[]",
                    result="null",
                )
            )
        self.assertEqual(RunStore(self.storage).get("orphan")["status"], "interrupted")

    def test_configuration_history_is_bounded_and_restores_original_content(self):
        settings = FileSettings(self.root / "config.yaml", True)
        history = ConfigurationHistory(self.storage, limit=2)
        for number in range(3):
            history.record(
                settings,
                {"revision": str(number), "yaml": f"number: {number}\n"},
                "fixture",
            )
        saved = history.list(settings)
        self.assertEqual(len(saved), 2)
        self.assertEqual(
            history.draft(settings, saved[-1]["id"], "config.yaml")["yaml"],
            "number: 1\n",
        )

    def test_atomic_legacy_import_preserves_history_keys_sources_and_sequence(self):
        legacy = self.root / "legacy"
        legacy.mkdir()
        key = Fernet.generate_key()
        token = Fernet(key).encrypt(b"credential")
        (legacy / "credential.key").write_bytes(key)
        with closing(sqlite3.connect(legacy / "swarmdeck.sqlite")) as db, db:
            db.execute(
                "CREATE TABLE stacks(name TEXT,source TEXT,token BLOB,deployed TEXT,commit_sha TEXT)"
            )
            db.execute(
                "INSERT INTO stacks VALUES(?,?,?,?,?)",
                (
                    "web",
                    '{"type":"editor","yaml":"services: {}"}',
                    token,
                    "previous",
                    "a" * 40,
                ),
            )
        with closing(sqlite3.connect(legacy / "checks.sqlite")) as db, db:
            db.execute(
                "CREATE TABLE checks(id TEXT, revision TEXT,state TEXT,paused INTEGER,failures INTEGER,successes INTEGER,checked REAL,last_success REAL,next_run REAL,message TEXT)"
            )
            db.execute(
                "INSERT INTO checks VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("probe", "a" * 64, "healthy", 1, 0, 1, 1, 1, 60, "healthy"),
            )
            db.execute(
                "CREATE TABLE check_history(sequence INTEGER,id TEXT,checked REAL,ok INTEGER,state TEXT,transition INTEGER,message TEXT,duration_ms INTEGER)"
            )
            db.execute(
                "INSERT INTO check_history VALUES(?,?,?,?,?,?,?,?)",
                (50, "probe", 1, 1, "healthy", 1, "healthy", 1),
            )
        folder = legacy / "targets" / "host" / "compose" / "app"
        folder.mkdir(parents=True)
        (folder / "source.json").write_text('{"type":"inline","yaml":"old"}')
        (folder / "compose.yaml").write_text("services: {}")
        before = (legacy / "swarmdeck.sqlite").read_bytes()
        import_legacy(self.storage, legacy)
        self.assertEqual((legacy / "swarmdeck.sqlite").read_bytes(), before)
        repository = StackSources(self.storage)
        self.assertEqual(
            repository.cipher().decrypt(repository.records("web")[1]), b"credential"
        )
        self.assertEqual(
            self.storage.documents("docker.compose", "host").get_json("app")["yaml"],
            "services: {}",
        )
        with self.storage.engine.begin() as db:
            row = db.execute(select(checks)).mappings().one()
            self.assertEqual(row["paused"], 1)
            inserted = db.execute(insert(check_history).values(id="probe", ok=1))
            self.assertGreater(inserted.inserted_primary_key[0], 50)
        with self.assertRaises(OperationError):
            import_legacy(self.storage, legacy)

    def test_transfer_round_trip_and_nonempty_destination_refusal(self):
        docs = self.storage.documents("example", "one")
        docs.put("file", b"\x00binary\xff")
        StackSources(self.storage).save(
            "web", {"type": "editor", "yaml": "services: {}"}, None
        )
        with tempfile.TemporaryDirectory() as directory:
            destination = Storage(directory)
            self.addCleanup(destination.engine.dispose)
            transfer(self.storage, destination)
            self.assertEqual(
                destination.documents("example", "one").get("file")["content"],
                b"\x00binary\xff",
            )
            with self.assertRaises(OperationError):
                transfer(self.storage, destination)
            with self.storage.engine.begin() as db:
                for table in reversed(metadata.sorted_tables):
                    db.execute(delete(table))
            transfer(destination, self.storage)
            self.assertEqual(docs.get("file")["content"], b"\x00binary\xff")


@unittest.skipUnless(
    POSTGRES, "Set DECLARACK_TEST_POSTGRES_URL to a disposable dedicated database."
)
class PostgreSQLStores(PortableStores):
    url = POSTGRES


class StorageConfiguration(unittest.TestCase):
    def test_database_url_file_and_conflicting_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "url"
            path.write_text("sqlite:///" + str(Path(directory) / "custom.sqlite"))
            with patch.dict(
                os.environ, {"DECLARACK_DATABASE_URL_FILE": str(path)}, clear=True
            ):
                self.assertIn("custom.sqlite", str(configured_url(directory)))
            with (
                patch.dict(
                    os.environ,
                    {
                        "DECLARACK_DATABASE_URL_FILE": str(path),
                        "DECLARACK_DATABASE_URL": "postgresql://example",
                    },
                    clear=True,
                ),
                self.assertRaises(ValueError),
            ):
                configured_url(directory)

    def test_legacy_storage_requires_explicit_import_and_url_errors_hide_credentials(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "checks.sqlite").touch()
            with self.assertRaisesRegex(OperationError, "import-legacy"):
                Storage(root)
            storage = Storage(root, allow_legacy=True)
            self.addCleanup(storage.engine.dispose)
            with self.assertRaisesRegex(OperationError, "import-legacy"):
                Storage(root)
            import_legacy(storage, root)
            reopened = Storage(root)
            reopened.engine.dispose()
            with self.assertRaises(OperationError) as error:
                Storage(root, "postgresql://name:do-not-display@127.0.0.1:1/missing")
            self.assertNotIn("do-not-display", str(error.exception))


class LegacyImportFailures(unittest.TestCase):
    def test_invalid_source_rolls_back_and_missing_encryption_key_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "legacy"
            source.mkdir()
            storage = Storage(root)
            self.addCleanup(storage.engine.dispose)
            path = source / "declarack.sqlite"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(
                    "CREATE TABLE stacks(name TEXT,source TEXT,token BLOB,deployed TEXT,commit_sha TEXT)"
                )
                db.execute(
                    "INSERT INTO stacks VALUES(?,?,?,?,?)",
                    (
                        "valid",
                        '{"type":"editor","yaml":"services: {}"}',
                        None,
                        None,
                        None,
                    ),
                )
                db.execute(
                    "INSERT INTO stacks VALUES(?,?,?,?,?)",
                    ("invalid", "not json", None, None, None),
                )
            with self.assertRaises(ValueError):
                import_legacy(storage, source)
            self.assertEqual(storage.documents("swarm.stacks").list(), [])
            self.assertIsNone(
                storage.documents("framework.storage").get("legacy-import")
            )
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("DELETE FROM stacks WHERE name=?", ("invalid",))
                db.execute(
                    "UPDATE stacks SET token=?",
                    (Fernet(Fernet.generate_key()).encrypt(b"old-credential"),),
                )
            with self.assertRaisesRegex(OperationError, "credential.key"):
                import_legacy(storage, source)
            self.assertEqual(storage.documents("swarm.stacks").list(), [])
            with self.assertRaisesRegex(OperationError, "recognized legacy"):
                import_legacy(storage, root / "missing")

    def test_transfer_source_open_does_not_create_or_upgrade_database(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "source.sqlite"
            with self.assertRaises(OperationError):
                Storage(root, "sqlite:///" + str(path), initialize=False)
            self.assertFalse(path.exists())
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE marker(value TEXT)")
                db.execute("INSERT INTO marker VALUES (?)", ("untouched",))
            before = path.read_bytes()
            with self.assertRaisesRegex(OperationError, "schema"):
                Storage(root, "sqlite:///" + str(path), initialize=False)
            self.assertEqual(path.read_bytes(), before)


class StorageCommands(unittest.TestCase):
    def test_transfer_command_reads_url_files_and_preserves_binary_data(self):
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = Storage(root / "source")
            source.documents("example").put("file", b"\x00binary\xff")
            source.engine.dispose()
            source_file = root / "source-url"
            source_file.write_text("sqlite:///" + str(root / "source/state.sqlite"))
            target_file = root / "target-url"
            target_file.write_text("sqlite:///" + str(root / "target.sqlite"))
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "backend.storage",
                    "transfer",
                    "--source-url-file",
                    str(source_file),
                    "--destination-url-file",
                    str(target_file),
                    "--data",
                    str(root / "runtime"),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(json.loads(result.stdout)["documents"], 1)
            target = Storage(root / "runtime", target_file.read_text())
            self.addCleanup(target.engine.dispose)
            self.assertEqual(
                target.documents("example").get("file")["content"], b"\x00binary\xff"
            )
