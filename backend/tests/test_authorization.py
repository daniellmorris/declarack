"""Authorization contracts use disposable accounts and mocked execution, never hosts."""

import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from flask import Flask, g, request
from sqlalchemy import delete

from backend.adapter_registry import discover
from backend.api_support import ApiError
from backend.auth.http import install_auth
from backend.auth.policy import ADMIN, Policy
from backend.auth.store import Accounts, token_hash
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError
from backend.storage import Storage
from backend.storage.schema import metadata

PASSWORD = "disposable-policy-password"
ROOT = Path(__file__).resolve().parents[1] / "adapters"


class Authorization(unittest.TestCase):
    url = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.storage = Storage(self.temp.name, self.url)
        with self.storage.transaction() as db:
            for table in reversed(metadata.sorted_tables):
                db.execute(delete(table))
        self.addCleanup(self.storage.engine.dispose)
        self.accounts = Accounts(self.storage)
        self.accounts.bootstrap(lambda: ("admin", PASSWORD))
        self.admin = self.accounts.list()[0]
        login = self.accounts.login("admin", PASSWORD, "test")
        self.principal = {
            "id": self.admin["id"],
            "session_hash": token_hash(login["token"]),
        }
        self.calls = []

        def call(path, *args, **kwargs):
            self.calls.append(path)
            return (
                [{"Id": "a" * 64, "Names": ["/fixture"], "State": "running"}]
                if path.startswith("/containers/json")
                else None
            )

        self.registry = discover([ROOT], {"docker_request": call})
        self.config = {
            "targets": {
                name: {
                    "connection": "docker_socket",
                    "socket": "/tmp/" + name,
                    "pages": ["containers"],
                }
                for name in ["one", "two"]
            },
            "roles": {
                "observer": {
                    "grants": [{"targets": ["one"], "operations": ["containers.list"]}]
                },
                "operator": {
                    "grants": [
                        {
                            "targets": ["one"],
                            "operations": ["containers.list", "containers.stop"],
                        }
                    ]
                },
                "account_reader": {"grants": [{"operations": ["system.users.read"]}]},
                "account_manager": {
                    "grants": [{"operations": ["system.users.manage"]}]
                },
            },
        }
        self.dashboard = Dashboard(self.config, self.registry)
        self.observer = self.accounts.create(
            "observer", PASSWORD, self.principal, ["observer"], self.dashboard.policy
        )
        self.app = Flask(__name__)
        for error_type in (ApiError, OperationError):
            self.app.register_error_handler(
                error_type, lambda error: ({"error": str(error)}, error.status)
            )
        install_auth(
            self.app, lambda: self.accounts, lambda: False, lambda: self.dashboard
        )
        self.app.add_url_rule(
            "/api/v1/targets",
            endpoint="targets",
            view_func=lambda: self.dashboard.policy.public(
                {**self.dashboard.public(), "settings": True}, g.auth["user"]
            ),
        )
        self.app.add_url_rule(
            "/api/v1/targets/<target>/operations/<operation>/run",
            endpoint="run",
            methods=["POST"],
            view_func=lambda target, operation: {
                "result": self.dashboard.run(target, operation, request.json)
            },
        )
        self.app.add_url_rule(
            "/api/raw", endpoint="raw", view_func=lambda: {"secret": "must not leak"}
        )
        self.app.add_url_rule(
            "/api/v1/settings",
            endpoint="settings",
            view_func=lambda: {"secret": "must not leak"},
        )
        self.client = self.app.test_client()
        self.login("observer")

    def login(self, name):
        result = self.client.post(
            "/api/v1/auth/login",
            json={"username": name, "password": PASSWORD},
            headers={"X-Declarack-Action": "1"},
        )
        self.assertEqual(result.status_code, 200, result.json)
        self.headers = {
            "X-Declarack-Action": "1",
            "X-Declarack-CSRF": result.json["csrf_token"],
        }

    def operation(self, name, target="one", **params):
        return self.client.post(
            "/api/v1/targets/" + target + "/operations/" + name + "/run",
            json=params,
            headers=self.headers,
        )

    def public_dashboard(self):
        config = deepcopy(self.config)
        config["pages"] = {
            name: {"title": name, "sources": {
                "inventory": {"target": "one", "operation": "containers.list"}
            }, "blocks": [{"id": "count", "type": "metric", "title": "Containers",
                            "value": "$count(data.inventory)"}]}
            for name in ("public_status", "private_status")
        }
        config["auth"] = {"anonymous": {"roles": ["observer"], "pages": ["public_status"]}}
        return config

    def test_anonymous_dashboard_and_default_deny(self):
        visitor = self.app.test_client()
        self.assertEqual(visitor.get("/api/v1/targets").status_code, 401)
        self.dashboard = Dashboard(self.public_dashboard(), self.registry)
        session = visitor.get("/api/v1/auth/session").json
        self.assertFalse(session["authenticated"])
        self.assertTrue(session["anonymous"])
        self.assertNotIn("csrf_token", session)
        public = visitor.get("/api/v1/targets").json
        self.assertEqual([p["id"] for p in public["pages"]], ["public_status"])
        self.assertEqual([t["id"] for t in public["targets"]], ["one"])
        self.assertEqual(public["targets"][0]["views"], [])
        self.assertEqual(public["targets"][0]["pages"], [])
        self.assertEqual(public["settings_sections"], [])
        self.assertEqual(public["environments"][0]["navigation"], [{"page": "public_status"}])
        self.assertTrue(public["capabilities"]["anonymous"])
        for path in ("/api/v1/settings", "/api/v1/users", "/api/v1/roles", "/api/raw"):
            self.assertEqual(visitor.get(path).status_code, 403, path)
        headers = {"X-Declarack-Action": "1"}
        route = "/api/v1/targets/one/operations/containers.list/run"
        self.assertEqual(visitor.post(route, json={}, headers=headers).status_code, 200)
        self.assertEqual(visitor.post(route, json={}).status_code, 403)
        self.assertEqual(visitor.post(route, json={}, headers={**headers, "Origin": "https://elsewhere.test"}).status_code, 403)
        self.assertEqual(visitor.post(route.replace("one/", "two/"), json={}, headers=headers).status_code, 403)
        self.calls.clear()
        self.assertEqual(visitor.post(route.replace("containers.list", "containers.stop"), json={"id": "a"*64}, headers=headers).status_code, 403)
        self.assertEqual(self.calls, [])
        self.assertEqual(visitor.post(route, json={"unexpected": "input"}, headers=headers).status_code, 400)
        reader = self.accounts.create("directory", PASSWORD, self.principal, ["account_reader"], self.dashboard.policy)
        self.assertTrue(reader)
        self.login("directory")
        self.assertEqual(self.operation("containers.list").status_code, 403)

        # A signed-in user is not switched to the anonymous principal.
        self.assertFalse(self.client.get("/api/v1/auth/session").json.get("anonymous", False))
        revision = session["authorization_revision"]
        config = self.public_dashboard()
        config["auth"]["anonymous"]["pages"] = ["private_status"]
        self.dashboard = Dashboard(config, self.registry)
        self.assertNotEqual(visitor.get("/api/v1/auth/session").json["authorization_revision"], revision)
        self.dashboard = Dashboard(self.config, self.registry)
        self.assertEqual(visitor.post(route, json={}, headers=headers).status_code, 401)

    def test_public_checks_are_scoped_redacted_and_read_only(self):
        from backend import server
        from backend.checks import CheckEngine

        config = deepcopy(self.config)
        config["checks"] = {name: {"target": "one", "title": name} for name in ("public_health", "private_health")}
        config["auth"] = {"anonymous": {"checks": ["public_health"]}}
        dashboard = Dashboard(config, self.registry)
        engine = CheckEngine(self.storage, lambda: dashboard)
        def failed_probe(_target):
            raise RuntimeError("secret upstream URL https://internal.test/?token=private")
        dashboard.probe = failed_probe
        engine.run("public_health")
        with patch.object(server, "DASHBOARD", dashboard), patch.object(server, "ACCOUNTS", self.accounts), patch.object(server, "CHECK_ENGINE", engine), patch.object(server, "DEMO", False):
            visitor = server.app.test_client()
            session = visitor.get("/api/v1/auth/session").json
            self.assertTrue(session["anonymous"])
            self.assertTrue(session["capabilities"]["checks.read"])
            catalog = visitor.get("/api/v1/checks")
            self.assertEqual(catalog.status_code, 200)
            self.assertEqual([c["id"] for c in catalog.json["checks"]], ["public_health"])
            detail = visitor.get("/api/v1/checks/public_health")
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(len(detail.json["history"]), 1)
            self.assertEqual(detail.json["history"][0]["message"], "Check failed.")
            for field in ("target", "operation", "inputs", "healthy", "notify", "revision"):
                self.assertNotIn(field, detail.json["check"])
            self.assertNotIn("secret upstream", detail.get_data(as_text=True))
            for name in ("private_health", "nonexistent"):
                self.assertEqual(visitor.get("/api/v1/checks/" + name).status_code, 404)
            for action in ("run", "pause", "resume"):
                self.assertEqual(visitor.post("/api/v1/checks/public_health/" + action, json={}, headers={"X-Declarack-Action": "1"}).status_code, 403)
            public = visitor.get("/api/v1/targets").json
            self.assertEqual(public["targets"], [])
            self.assertEqual(public["pages"], [])
            self.assertEqual(public["environments"][0]["navigation"], [{"item": "checks"}])
            dashboard.policy.anonymous.checks = []
            self.assertEqual(visitor.get("/api/v1/checks").status_code, 401)
        config["auth"]["anonymous"]["checks"] = ["missing"]
        with self.assertRaises(ConfigError):
            Dashboard(config, self.registry)

    def test_anonymous_activation_and_private_resource_links(self):
        from backend.configuration.editor import activation

        config = self.public_dashboard()
        config["pages"]["public_status"]["blocks"][0].update(target="one", view="containers")
        candidate = Dashboard(config, self.registry)
        self.assertEqual(activation(candidate, self.dashboard), [])
        public = candidate.policy.public(candidate.public(), candidate.policy.anonymous.user())
        block = public["pages"][0]["blocks"][0]
        self.assertNotIn("target", block)
        self.assertNotIn("view", block)
        config["auth"]["session_hours"] = 12
        self.assertTrue(activation(Dashboard(config, self.registry), candidate))

    def test_anonymous_configuration_rejects_excess_authority(self):
        cases = []
        for field, value in (("roles", ["administrator"]), ("roles", ["operator"]),
                             ("roles", ["account_reader"]), ("roles", []),
                             ("pages", ["missing"]), ("pages", [])):
            config = self.public_dashboard()
            config["auth"]["anonymous"][field] = value
            cases.append(config)
        config = self.public_dashboard()
        config["auth"]["anonymous"]["enabled"] = True
        cases.append(config)
        config = self.public_dashboard()
        config["pages"]["public_status"]["blocks"] = [{"id": "resource", "type": "view", "target": "one", "view": "containers"}]
        cases.append(config)
        for config in cases:
            with self.subTest(config=config["auth"]), self.assertRaises(ConfigError):
                Dashboard(config, self.registry)

    def test_anonymous_fixed_inputs_and_request_limits(self):
        config = self.public_dashboard()
        registry = deepcopy(self.registry)
        registry.operations["containers.list"]["bindings"]["docker_standalone"]["inputs"] = {
            "scope": {"type": "string", "default": "public"}
        }
        config["pages"]["public_status"]["sources"]["inventory"]["inputs"] = {"scope": "public"}
        self.dashboard = Dashboard(config, registry)
        access = self.dashboard.policy.anonymous
        access.guard("one", "containers.list", {})
        access.guard("one", "containers.list", {"scope": "public"})
        with self.assertRaises(OperationError):
            access.guard("one", "containers.list", {"scope": "private"})
        for _ in range(120):
            access.admit("disposable-peer")
        with self.assertRaises(OperationError) as error:
            access.admit("disposable-peer")
        self.assertEqual(error.exception.status, 429)

    def test_target_scope_and_direct_request_enforcement(self):
        self.assertEqual(self.operation("containers.list").status_code, 200)
        self.calls.clear()
        self.assertEqual(
            self.operation("containers.stop", id="a" * 64).status_code, 403
        )
        self.assertEqual(self.operation("containers.list", "two").status_code, 403)
        self.assertEqual(self.client.get("/api/raw").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/settings").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/notifications").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/notifications/preview", json={}, headers=self.headers).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/settings/notifications").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/notifications/phone/test", json={}, headers=self.headers).status_code, 403)
        self.assertEqual(self.calls, [])

    def test_metadata_omits_forbidden_targets_details_and_actions(self):
        value = self.client.get("/api/v1/targets").json
        self.assertEqual([t["id"] for t in value["targets"]], ["one"])
        feature = value["targets"][0]['views'][0]
        self.assertNotIn("details", feature)
        self.assertEqual(feature["actions"], [])
        self.assertFalse(value["settings"])
        self.assertNotIn("two", str(value))

    def test_background_and_bulk_delegation_remain_unavailable(self):
        self.accounts.create(
            "operator", PASSWORD, self.principal, ["operator"], self.dashboard.policy
        )
        self.login("operator")
        value = self.client.get("/api/v1/targets").json
        actions = value["targets"][0]['views'][0]["actions"]
        self.assertTrue(actions)
        self.assertFalse(any(action.get("bulk") for action in actions))
        self.dashboard.targets["one"][3]["containers.stop"]["execution"] = "background"
        self.calls.clear()
        self.assertEqual(
            self.operation("containers.stop", id="a" * 64).status_code, 403
        )
        self.assertEqual(self.calls, [])

    def test_active_role_change_revokes_existing_session_operation_access(self):
        self.accounts.create(
            "operator", PASSWORD, self.principal, ["operator"], self.dashboard.policy
        )
        self.login("operator")
        self.assertEqual(
            self.operation("containers.stop", id="a" * 64).status_code, 200
        )
        self.config["roles"]["operator"]["grants"][0]["operations"] = [
            "containers.list"
        ]
        self.dashboard = Dashboard(self.config, self.registry)
        self.assertEqual(
            self.operation("containers.stop", id="a" * 64).status_code, 403
        )
        self.assertEqual(self.operation("containers.list").status_code, 200)

    def test_account_manager_cannot_reset_or_assign_administrator(self):
        self.accounts.create(
            "manager",
            PASSWORD,
            self.principal,
            ["account_manager"],
            self.dashboard.policy,
        )
        self.login("manager")
        denied = self.client.patch(
            "/api/v1/users/" + self.admin["id"],
            json={"password": PASSWORD + "changed"},
            headers=self.headers,
        )
        self.assertEqual(denied.status_code, 403)
        denied = self.client.post(
            "/api/v1/users",
            json={"username": "escalation", "password": PASSWORD, "roles": [ADMIN]},
            headers=self.headers,
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(len(self.accounts.list()), 3)

    def test_role_removal_requires_reassignment_and_last_admin_is_protected(self):
        candidate = deepcopy(self.config)
        del candidate["roles"]["observer"]
        with self.assertRaises(OperationError):
            self.accounts.validate_policy(Dashboard(candidate, self.registry).policy)
        with self.assertRaises(OperationError):
            self.accounts.change(
                self.admin["id"],
                {"roles": ["observer"]},
                self.principal,
                self.dashboard.policy,
            )

    def test_reserved_roles_unknown_targets_and_wildcards_are_rejected(self):
        for roles in (
            {ADMIN: {}},
            {"bad": {"grants": [{"operations": ["*"], "targets": ["one"]}]}},
            {
                "bad": {
                    "grants": [
                        {"operations": ["containers.list"], "targets": ["missing"]}
                    ]
                }
            },
        ):
            with self.assertRaises(ConfigError):
                Policy(roles, self.dashboard.targets)

    def test_terminal_transport_requires_owner_target_and_current_open_permission(self):
        from dataclasses import replace

        terminal = self.registry.executors["docker.terminal"]
        self.registry.executors["docker.terminal"] = replace(
            terminal,
            execute=lambda target, binding, inputs: {"session": "fixture-session-token"}
            if binding["operation"] == "open"
            else {"data": "fixture"},
        )
        self.config["roles"]["terminal_user"] = {
            "grants": [
                {
                    "targets": ["one"],
                    "operations": ["containers.list", "containers.terminal.open"],
                }
            ]
        }
        self.dashboard = Dashboard(self.config, self.registry)
        for name in ["owner", "other"]:
            self.accounts.create(
                name, PASSWORD, self.principal, ["terminal_user"], self.dashboard.policy
            )
        self.login("owner")
        opened = self.operation(
            "containers.terminal.open", id="a" * 64, shell="/bin/sh", cols=80, rows=24
        )
        self.assertEqual(opened.status_code, 200, opened.json)
        token = opened.json["result"]["session"]
        self.assertEqual(
            self.operation("containers.terminal.read", session=token).status_code, 200
        )
        self.assertEqual(
            self.operation(
                "containers.terminal.read", "two", session=token
            ).status_code,
            403,
        )
        self.login("other")
        self.assertEqual(
            self.operation("containers.terminal.read", session=token).status_code, 403
        )
        self.login("owner")
        self.config["roles"]["terminal_user"]["grants"][0]["operations"] = [
            "containers.list"
        ]
        self.dashboard = Dashboard(self.config, self.registry)
        self.assertEqual(
            self.operation("containers.terminal.read", session=token).status_code, 403
        )


@unittest.skipUnless(
    os.environ.get("DECLARACK_TEST_POSTGRES_URL"),
    "Set a disposable PostgreSQL test URL",
)
class PostgreSQLAuthorization(Authorization):
    url = os.environ.get("DECLARACK_TEST_POSTGRES_URL")
