"""Authorization contracts use disposable accounts and mocked execution, never hosts."""

import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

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
