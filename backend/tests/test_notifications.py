"""Notification integration contracts use local disposable destinations only."""

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import yaml
from sqlalchemy import update

from backend import server
from backend.checks import CheckEngine
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration.notifications import NotificationEditor
from backend.configuration_store import FileSettings
from backend.errors import ConfigError, OperationError
from backend.notifications import NotificationEngine
from backend.storage.schema import notifications


class Notifications(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "config.yaml"
        self.config = {
            "targets": {
                "host": {
                    "connection": "http",
                    "base_url": "http://127.0.0.1:1",
                    "pages": [],
                }
            },
            "notifications": {"phone": {"url": {"value": "json://127.0.0.1:1"}}},
            "checks": {
                "ready": {
                    "target": "host",
                    "failure_threshold": 2,
                    "recovery_threshold": 2,
                    "notify": ["phone"],
                }
            },
        }
        self.dashboard = self.load()
        self.engine = NotificationEngine(self.temp.name, lambda: self.dashboard)
        self.addCleanup(self.engine.close)

    def load(self):
        self.path.write_text(yaml.safe_dump(self.config))
        return server.load_dashboard(self.path)

    def rows(self):
        return self.engine.status()["deliveries"]

    def test_validation_and_routing_do_not_reset_health_revision(self):
        revision = self.dashboard.checks["ready"]["revision"]
        self.config["checks"]["ready"]["notify"] = []
        self.assertEqual(self.load().checks["ready"]["revision"], revision)
        for invalid in (
            [],
            {"bad": {"url": {"value": "not-a-provider://secret"}}},
            {"bad": {"url": {"value": "json://localhost json://other"}}},
            {"bad": {"url": {"file": "relative"}}},
            {"bad": {"url": {"value": "json://localhost"}, "enabled": "yes"}},
        ):
            with self.subTest(invalid=invalid):
                self.config["notifications"] = invalid
                with self.assertRaises(ConfigError):
                    self.load()
        self.config["notifications"] = {"phone": {"url": {"value": "json://localhost"}}}
        for routes in (["missing"], ["phone", "phone"], "phone", [None]):
            self.config["checks"]["ready"]["notify"] = routes
            with self.subTest(routes=routes), self.assertRaises(ConfigError):
                self.load()

    def test_failure_recovery_only_and_atomic_rollback(self):
        checks = CheckEngine(
            self.engine.storage, lambda: self.dashboard, notifications=self.engine
        )
        self.dashboard.probe = Mock(side_effect=RuntimeError("secret upstream data"))
        checks.run("ready")
        self.assertEqual(self.rows(), [])
        checks.run("ready")
        checks.run("ready")
        self.assertEqual([row["event"] for row in self.rows()], ["failing"])
        self.assertNotIn("secret", self.rows()[0]["body"])
        self.dashboard.probe.side_effect = None
        checks.run("ready")
        self.assertEqual(len(self.rows()), 1)
        checks.run("ready")
        checks.run("ready")
        self.assertEqual({row["event"] for row in self.rows()}, {"failing", "healthy"})
        self.assertEqual(len(self.rows()), 2)
        with self.assertRaises(RuntimeError):
            with self.engine.transaction() as db:
                self.engine.enqueue(db, "phone", "test", "rollback", "body")
                raise RuntimeError("rollback")
        self.assertEqual(len(self.rows()), 2)

    def test_initial_healthy_does_not_notify_and_paused_checks_do_not_alert(self):
        checks = CheckEngine(
            self.engine.storage, lambda: self.dashboard, notifications=self.engine
        )
        self.dashboard.probe = Mock()
        checks.run("ready")
        checks.run("ready")
        self.assertEqual(self.rows(), [])

        def pause_during_probe(target):
            checks.pause("ready", True)
            raise RuntimeError("failed")

        self.dashboard.probe.side_effect = pause_during_probe
        self.config["checks"]["ready"]["failure_threshold"] = 1
        self.dashboard = self.load()
        self.dashboard.probe = Mock(side_effect=pause_during_probe)
        checks.run("ready")
        self.assertEqual(self.rows(), [])

    def test_dedup_capacity_retries_and_redaction(self):
        with self.engine.transaction() as db:
            self.engine.enqueue(db, "phone", "test", "title", "body", event_id="same")
            self.engine.enqueue(db, "phone", "test", "title", "body", event_id="same")
        self.assertEqual(len(self.rows()), 1)
        provider = self.dashboard.registry.notification_providers["apprise"]
        with patch.object(provider, "send", side_effect=RuntimeError("secret-url")):
            for attempt in range(1, 6):
                self.engine.deliver(self.engine.claim())
                row = self.rows()[0]
                self.assertEqual(row["attempts"], attempt)
                self.assertNotIn("secret-url", json.dumps(row))
                if attempt < 5:
                    self.assertEqual(row["status"], "pending")
                    self.assertIsNone(self.engine.claim())
                    with self.engine.transaction() as db:
                        db.execute(update(notifications).values(next_run=0))
            self.assertEqual(self.rows()[0]["status"], "failed")
        with patch("backend.notifications.PENDING_LIMIT", 1):
            self.engine.test("phone")
            with self.assertRaises(OperationError):
                self.engine.test("phone")
            with self.engine.transaction() as db:
                self.engine.enqueue(
                    db, "phone", "failing", "overflow", "body", check_id="ready"
                )
        self.assertIn("Queue full", self.rows()[0]["message"])

    def test_changed_disabled_removed_destination_cancel_and_file_secret(self):
        path = Path(self.temp.name) / "url.txt"
        path.write_text("json://127.0.0.1:1\n")
        self.config["notifications"]["phone"]["url"] = {"file": str(path)}
        self.dashboard = self.load()
        self.engine.test("phone")
        provider = self.dashboard.registry.notification_providers["apprise"]
        with patch.object(provider, "send", return_value=True) as send:
            self.engine.deliver(self.engine.claim())
            self.assertEqual(send.call_args.args[0], "json://127.0.0.1:1")
        self.engine.test("phone")
        self.config["notifications"]["phone"]["enabled"] = False
        self.dashboard = self.load()
        self.engine.deliver(self.engine.claim())
        self.assertEqual(self.rows()[0]["status"], "cancelled")
        with self.assertRaises(OperationError):
            self.engine.test("phone")
        self.assertNotIn(str(path), json.dumps(self.engine.status()))

    def test_worker_restart_recovers_interrupted_delivery_and_retention(self):
        self.engine.test("phone")
        self.engine.claim()
        provider = self.dashboard.registry.notification_providers["apprise"]
        with patch.object(provider, "send", return_value=True):
            self.engine.start()
            deadline = time.monotonic() + 5
            while self.rows()[0]["status"] != "sent" and time.monotonic() < deadline:
                self.engine.stop.wait(0.02)
            self.engine.close()
        self.assertEqual(self.rows()[0]["status"], "sent")
        self.assertEqual(self.rows()[0]["attempts"], 2)
        replacement = NotificationEngine(self.engine.storage, lambda: self.dashboard)
        self.assertEqual(replacement.status(), self.engine.status())
        with (
            patch("backend.notifications.HISTORY_LIMIT", 2),
            patch.object(provider, "send", return_value=True),
        ):
            for _ in range(4):
                replacement.test("phone")
                replacement.deliver(replacement.claim())
        self.assertEqual(len(self.rows()), 2)

    def test_real_apprise_http_delivery(self):
        received = []

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(
                    json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                )
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        receiver = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        self.addCleanup(receiver.server_close)
        self.addCleanup(receiver.shutdown)
        thread = threading.Thread(target=receiver.serve_forever, daemon=True)
        thread.start()
        self.config["notifications"]["phone"]["url"]["value"] = (
            f"json://127.0.0.1:{receiver.server_port}"
        )
        self.dashboard = self.load()
        self.engine.test("phone")
        self.engine.deliver(self.engine.claim())
        self.assertEqual(self.rows()[0]["status"], "sent")
        self.assertEqual(received[0]["title"], "Declarack test notification")

    def test_slack_footer_defaults_and_explicit_override(self):
        from backend.adapters.apprise.adapter import Delivery

        for suffix, expected in (("", False), ("?footer=yes", True), ("?footer=no", False)):
            with self.subTest(suffix=suffix):
                client = Delivery.client(
                    "https://hooks.slack.com/services/T123/B123/example" + suffix
                )
                response = Mock(status_code=200, content=b"ok", text="ok")
                with patch("apprise.plugins.slack.requests.request", return_value=response) as request:
                    self.assertTrue(client.notify(title="Home Assistant", body="Recovered"))
                payload = json.loads(request.call_args.kwargs["data"])
                self.assertEqual("footer" in payload["attachments"][0], expected)

    def test_editor_review_save_routing_and_secret_preservation(self):
        settings = FileSettings(self.path, writable=True)
        editor = NotificationEditor(
            ConfigurationEditor(
                settings, self.dashboard, ConfigurationHistory(self.engine.storage)
            )
        )
        catalog = editor.catalog()
        body = {
            "revision": catalog["revision"],
            "id": "phone",
            "profile": {"url": {"value": "json://localhost"}, "label": "Phone"},
        }
        draft = editor.draft(body)
        self.assertTrue(draft["review"]["valid"])
        self.assertIn(
            "notifications", [item["section"] for item in draft["review"]["sections"]]
        )
        with self.assertRaises(OperationError):
            editor.draft({**body, "revision": "stale"})
        with self.assertRaises(OperationError):
            editor.draft({**body, "remove": True})
        routing = editor.routing(
            {"revision": catalog["revision"], "check": "ready", "notify": []}
        )
        self.assertEqual(
            yaml.safe_load(routing["draft"]["yaml"])["checks"]["ready"]["notify"], []
        )
        self.assertEqual(
            yaml.safe_load(routing["draft"]["yaml"])["notifications"],
            self.config["notifications"],
        )
        with self.assertRaises(OperationError):
            editor.routing(
                {
                    "revision": catalog["revision"],
                    "check": "ready",
                    "notify": ["missing"],
                }
            )

    def test_slow_delivery_does_not_block_other_destinations_or_checks(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        self.config["notifications"]["fast"] = {"url": {"value": "json://localhost:2"}}
        self.dashboard = self.load()
        provider = self.dashboard.registry.notification_providers["apprise"]

        def send(url, *args):
            if url.endswith(":1"):
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("fixture deadline")
            return True

        with patch.object(provider, "send", side_effect=send):
            self.engine.test("phone")
            self.engine.start()
            self.assertTrue(entered.wait(5))
            self.engine.test("fast")
            checks = CheckEngine(
                self.engine.storage, lambda: self.dashboard, notifications=self.engine
            )
            self.dashboard.probe = Mock()
            checks.run("ready")
            self.assertEqual(checks.status("ready")["check"]["successes"], 1)
            deadline = time.monotonic() + 4
            while (
                not any(
                    row["destination"] == "fast" and row["status"] == "sent"
                    for row in self.rows()
                )
                and time.monotonic() < deadline
            ):
                self.engine.stop.wait(0.02)
            self.assertTrue(
                any(
                    row["destination"] == "fast" and row["status"] == "sent"
                    for row in self.rows()
                )
            )
            self.assertTrue(
                any(
                    row["destination"] == "phone" and row["status"] == "sending"
                    for row in self.rows()
                )
            )
            release.set()
            self.engine.close()

    def test_adapter_process_has_hard_deadline_without_secret_arguments(self):
        import subprocess

        provider = self.dashboard.registry.notification_providers["apprise"]
        with patch(
            "subprocess.run", side_effect=subprocess.TimeoutExpired("delivery", 35)
        ) as run:
            self.assertFalse(
                provider.send("json://localhost/private-token", "title", "body", "test")
            )
            self.assertEqual(run.call_args.kwargs["timeout"], 35)
            self.assertNotIn("private-token", " ".join(run.call_args.args[0]))

    def test_expired_claim_recovers_without_restart_and_never_exceeds_attempt_limit(
        self,
    ):
        self.engine.test("phone")
        old = self.engine.claim()
        self.assertIsNone(self.engine.claim())
        with self.engine.transaction() as db:
            db.execute(update(notifications).values(next_run=0))
        recovered = self.engine.claim()
        self.assertEqual(recovered["attempts"], 2)
        provider = self.dashboard.registry.notification_providers["apprise"]
        with patch.object(provider, "send", return_value=True):
            self.engine.deliver(old)
        self.assertEqual(self.rows()[0]["status"], "sending")
        with self.engine.transaction() as db:
            db.execute(update(notifications).values(next_run=0, attempts=5))
        self.assertIsNone(self.engine.claim())
        self.assertEqual(self.rows()[0]["status"], "failed")
        self.assertEqual(self.rows()[0]["attempts"], 5)
