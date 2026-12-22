"""Authenticated MCP transport, configuration lifecycle, scopes and revocation."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import server
from backend.auth.mcp_tokens import NAMESPACE
from backend.auth.store import Accounts, token_hash
from backend.configuration.managed import DatabaseSettings
from backend.configuration_store import FolderSettings
from backend.identity import current_actor
from backend.mcp.guidance import read_resource, resources
from backend.storage import Storage

PASSWORD = "mcp-test-administrator-password"


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        folder = root / "config"
        folder.mkdir()
        (folder / "00-base.yaml").write_text("targets: {}\n")
        self.storage = Storage(root / "data")
        self.addCleanup(self.storage.engine.dispose)
        dashboard = server.load_dashboard(folder)
        self.settings = DatabaseSettings(
            FolderSettings(folder, True), self.storage, dashboard.registry
        )
        dashboard = server.Dashboard(
            self.settings.active()["config"], dashboard.registry
        )
        dashboard.configuration_revision = self.settings.active()["revision"]
        self.accounts = Accounts(self.storage)
        self.accounts.bootstrap(lambda: ("admin", PASSWORD))
        self.patch = patch.multiple(
            server,
            ACCOUNTS=self.accounts,
            SETTINGS=self.settings,
            DASHBOARD=dashboard,
            DATA=root / "data",
            DEMO=False,
        )
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.client = server.app.test_client()
        result = self.client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": PASSWORD},
            headers={"X-Declarack-Action": "1"},
        )
        self.assertEqual(result.status_code, 200, result.json)
        self.user = result.json["user"]
        self.headers = {
            "X-Declarack-Action": "1",
            "X-Declarack-CSRF": result.json["csrf_token"],
        }
        self.mcp = server.app.test_client(use_cookies=False)
        self.token = self.create_token()["token"]

    def create_token(self, scopes=None, **extra):
        response = self.client.post(
            "/api/v1/settings/mcp/tokens",
            json={
                "name": "Test assistant",
                "days": 7,
                "scopes": scopes or ["read", "configure", "activate"],
                **extra,
            },
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 201, response.json)
        return response.json

    def rpc(self, method, params=None, token=None, **headers):
        return self.mcp.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            headers={
                "Authorization": "Bearer " + (token or self.token),
                "Accept": "application/json, text/event-stream",
                **headers,
            },
        )

    def tool(self, name, arguments=None, **kwargs):
        response = self.rpc(
            "tools/call", {"name": name, "arguments": arguments or {}}, **kwargs
        )
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["result"]

    def test_handshake_resources_prompts_and_notifications(self):
        response = self.rpc(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "clientInfo": {"name": "Fixture", "version": "1"},
            },
        )
        self.assertEqual(response.json["result"]["protocolVersion"], "2025-11-25")
        self.assertIn("tools", response.json["result"]["capabilities"])
        self.assertIsNone(current_actor.get())
        self.assertEqual(self.rpc("ping").json["result"], {})
        catalog = self.rpc("resources/list").json["result"]["resources"]
        self.assertGreater(len(catalog), 10)
        for resource in catalog:
            value = self.rpc("resources/read", {"uri": resource["uri"]}).json["result"]
            self.assertTrue(value["contents"][0]["text"])
        self.assertIn("setup", str(self.rpc("prompts/list").json))
        self.assertIn(
            "configuration_guidance",
            str(self.rpc("prompts/get", {"name": "setup"}).json),
        )
        response = self.mcp.post(
            "/mcp",
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers={
                "Authorization": "Bearer " + self.token,
                "Accept": "application/json, text/event-stream",
            },
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data, b"")
        self.assertEqual(self.rpc("not-real").json["error"]["code"], -32601)
        self.assertEqual(
            self.rpc("resources/read", {"uri": "file:///etc/passwd"}).json["error"][
                "code"
            ],
            -32602,
        )

    def test_no_anonymous_cookie_query_or_unrelated_api_token_access(self):
        self.assertEqual(self.mcp.post("/mcp", json={}).status_code, 401)
        self.assertEqual(
            self.client.post("/mcp", json={}, headers=self.headers).status_code, 401
        )
        self.assertEqual(
            self.mcp.post("/mcp?access_token=" + self.token, json={}).status_code, 401
        )
        self.assertEqual(
            self.mcp.get(
                "/api/v1/settings", headers={"Authorization": "Bearer " + self.token}
            ).status_code,
            401,
        )
        for method in ("GET", "DELETE"):
            self.assertEqual(self.mcp.open("/mcp", method=method).status_code, 401)
            self.assertEqual(
                self.mcp.open(
                    "/mcp",
                    method=method,
                    headers={"Authorization": "Bearer " + self.token},
                ).status_code,
                405,
            )
        self.assertEqual(
            self.rpc("ping", Origin="https://evil.example").status_code, 403
        )
        self.assertEqual(
            self.rpc("ping", **{"Sec-Fetch-Site": "cross-site"}).status_code, 403
        )
        self.assertEqual(
            self.rpc("ping", **{"MCP-Protocol-Version": "unsupported"}).status_code, 400
        )
        self.assertEqual(self.rpc("ping", Accept="application/json").status_code, 406)
        self.assertEqual(
            self.client.post(
                "/api/v1/settings/mcp/tokens", json={"name": "x"}
            ).status_code,
            403,
        )

    def test_only_administrators_can_manage_mcp_and_owner_tokens_are_isolated(self):
        session_token = self.client.get_cookie("declarack_session").value
        principal = {"id": self.user["id"], "session_hash": token_hash(session_token)}
        reader = self.accounts.create(
            "reader", "reader-fixture-password", principal, roles=[]
        )
        other = self.accounts.create("other-admin", "other-fixture-password", principal)
        client = server.app.test_client()
        result = client.post(
            "/api/v1/auth/login",
            json={"username": "reader", "password": "reader-fixture-password"},
            headers={"X-Declarack-Action": "1"},
        )
        headers = {
            "X-Declarack-Action": "1",
            "X-Declarack-CSRF": result.json["csrf_token"],
        }
        self.assertEqual(client.get("/api/v1/settings/mcp").status_code, 403)
        self.assertEqual(
            client.post(
                "/api/v1/settings/mcp/tokens", json={"name": "denied"}, headers=headers
            ).status_code,
            403,
        )
        result = client.post(
            "/api/v1/auth/login",
            json={"username": "other-admin", "password": "other-fixture-password"},
            headers={"X-Declarack-Action": "1"},
        )
        headers["X-Declarack-CSRF"] = result.json["csrf_token"]
        self.assertEqual(client.get("/api/v1/settings/mcp").json["tokens"], [])
        client.delete(
            "/api/v1/settings/mcp/tokens/" + token_hash(self.token), headers=headers
        )
        self.assertEqual(self.rpc("ping").status_code, 200)
        self.assertEqual(
            self.rpc("ping", token="dcmcp_" + "/" * 32 + "_" + "A" * 43).status_code,
            401,
        )
        self.assertNotEqual(reader["id"], other["id"])

    def test_read_scopes_cannot_save_or_activate_or_mint_tokens(self):
        token = self.create_token(["read"])["token"]
        names = [
            t["name"]
            for t in self.rpc("tools/list", token=token).json["result"]["tools"]
        ]
        self.assertEqual(names, ["configuration_guidance", "configuration_read"])
        for name in (
            "configuration_review",
            "configuration_save",
            "configuration_activate",
        ):
            self.assertTrue(self.tool(name, token=token)["isError"])
        self.assertEqual(
            self.rpc("tools/call", {"name": "user.create"}).json["error"]["code"],
            -32602,
        )
        self.assertEqual(
            self.rpc("tools/call", {"name": "operations.run"}).json["error"]["code"],
            -32602,
        )
        token = self.create_token(["read", "configure"])["token"]
        self.assertTrue(
            self.tool(
                "configuration_activate",
                {"revision": self.settings.read()["revision"]},
                token=token,
            )["isError"]
        )

    def test_full_review_save_and_separate_activation_with_stale_protection(self):
        before = self.tool("configuration_read")["structuredContent"]
        guidance = self.tool("configuration_guidance")["structuredContent"]
        self.assertEqual(
            guidance["suggestions"][0]["title"], "Connect your first server"
        )
        draft = {
            "revision": before["revision"],
            "path": "10-server.yaml",
            "yaml": "targets:\n  lab:\n    connection: docker_socket\n    socket: /tmp/mcp-fixture.sock\n    pages: [containers]\n",
            "existing": False,
        }
        review = self.tool("configuration_review", draft)
        self.assertFalse(review["isError"], review)
        review = review["structuredContent"]
        self.assertIn("lab", review["effective_diff"]["text"])
        self.assertNotIn("lab", server.DASHBOARD.targets)
        self.assertTrue(
            self.tool("configuration_save", {**draft, "digest": "wrong"})["isError"]
        )
        saved = self.tool("configuration_save", {**draft, "digest": review["digest"]})
        self.assertFalse(saved["isError"], saved)
        self.assertNotIn("lab", server.DASHBOARD.targets)
        self.assertTrue(self.tool("configuration_review", draft)["isError"])
        self.assertTrue(
            self.tool("configuration_activate", {"revision": before["revision"]})[
                "isError"
            ]
        )
        activated = self.tool(
            "configuration_activate", {"revision": self.settings.read()["revision"]}
        )
        self.assertFalse(activated["isError"], activated)
        self.assertIn("lab", server.DASHBOARD.targets)
        self.assertFalse(self.settings.read()["pending_activation"])
        # Writes go to the database, without altering the seed file/folder.
        self.assertFalse((self.settings.path / "10-server.yaml").exists())

    def test_two_connections_cannot_save_or_activate_a_stale_review(self):
        second_token = self.create_token(["read", "configure", "activate"])["token"]
        before = self.tool("configuration_read")["structuredContent"]
        def draft(name, revision):
            return {
                "path": f"10-{name}.yaml",
                "revision": revision,
                "existing": False,
                "yaml": f"targets:\n  {name}:\n    connection: http\n    base_url: https://example.invalid\n    pages: []\n",
            }

        first = draft("first", before["revision"])
        second = draft("second", before["revision"])
        first_review = self.tool("configuration_review", first)["structuredContent"]
        second_review = self.tool("configuration_review", second, token=second_token)["structuredContent"]
        saved = self.tool("configuration_save", {**first, "digest": first_review["digest"]})["structuredContent"]
        stale = self.tool(
            "configuration_save", {**second, "digest": second_review["digest"]}, token=second_token
        )
        self.assertTrue(stale["isError"])
        self.assertEqual(self.settings.read()["revision"], saved["revision"])
        second["revision"] = saved["revision"]
        second_review = self.tool("configuration_review", second, token=second_token)["structuredContent"]
        final = self.tool(
            "configuration_save", {**second, "digest": second_review["digest"]}, token=second_token
        )["structuredContent"]
        self.assertTrue(self.tool("configuration_activate", {"revision": saved["revision"]})["isError"])
        self.assertEqual(self.settings.active()["revision"], before["active_revision"])
        self.assertFalse(self.tool("configuration_activate", {"revision": final["revision"]})["isError"])
        self.assertEqual(set(server.DASHBOARD.targets), {"first", "second"})

    def test_invalid_yaml_paths_arguments_and_changed_draft_are_rejected(self):
        revision = self.settings.read()["revision"]
        for arguments in (
            {"revision": revision, "yaml": "targets: ["},
            {"revision": revision, "yaml": "targets: {}", "path": "../escape.yaml"},
            {"revision": revision, "yaml": "targets: {}", "extra": "bad"},
            {"revision": 7, "yaml": "targets: {}"},
        ):
            result = self.tool("configuration_review", arguments)
            self.assertTrue(result["isError"], result)
        draft = {
            "revision": revision,
            "path": "00-base.yaml",
            "existing": True,
            "yaml": "targets: {}\n# approved",
        }
        review = self.tool("configuration_review", draft)["structuredContent"]
        self.assertTrue(
            self.tool(
                "configuration_save",
                {
                    **draft,
                    "yaml": draft["yaml"] + " changed",
                    "digest": review["digest"],
                },
            )["isError"]
        )

    def test_token_hash_expiry_revocation_and_browser_lifecycle(self):
        records = self.client.get("/api/v1/settings/mcp").json["tokens"]
        self.assertNotIn(self.token, json.dumps(records))
        record = records[0]
        self.assertEqual(record["id"], token_hash(self.token))
        store = self.storage.documents(NAMESPACE, self.user["id"])
        value = store.get_json(record["id"])
        store.put_json(record["id"], {**value, "expires": time.time() - 1})
        self.assertEqual(self.rpc("ping").status_code, 401)
        token = self.create_token()
        self.assertEqual(
            self.client.delete(
                "/api/v1/settings/mcp/tokens/" + token["id"], headers=self.headers
            ).status_code,
            200,
        )
        self.assertEqual(self.rpc("ping", token=token["token"]).status_code, 401)
        token = self.create_token()
        result = self.client.post(
            "/api/v1/users/" + self.user["id"] + "/revoke-sessions",
            json={},
            headers=self.headers,
        )
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.rpc("ping", token=token["token"]).status_code, 401)
        self.assertEqual(store.list(), [])

    def test_account_password_reset_revokes_mcp_credentials(self):
        response = self.client.patch(
            "/api/v1/users/" + self.user["id"],
            json={"password": "new-fixture-password-123"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.rpc("ping").status_code, 401)

    def test_token_creation_validation_and_limit(self):
        for body in (
            {"name": ""},
            {"name": "x", "days": 0},
            {"name": "x", "days": True},
            {"name": "x", "scopes": ["activate"]},
            {"name": "x", "scopes": ["read", "admin"]},
            {"name": "x", "scopes": ["workload_read"]},
            {"name": "x", "scopes": ["workload_read"], "targets": ["missing"]},
            {"name": "x", "scopes": ["read", "workload_read"]},
            {"name": "x", "scopes": ["workload_deploy"]},
        ):
            self.assertEqual(
                self.client.post(
                    "/api/v1/settings/mcp/tokens", json=body, headers=self.headers
                ).status_code,
                400,
            )
        for _ in range(19):
            self.create_token()
        self.assertEqual(
            self.client.post(
                "/api/v1/settings/mcp/tokens",
                json={"name": "overflow"},
                headers=self.headers,
            ).status_code,
            409,
        )

    def test_workload_token_is_bound_to_target_and_separate_from_configuration(self):
        dashboard = server.DASHBOARD
        fixture = {
            "allowed": (
                {"label": "Allowed", "socket": "/scope.sock"},
                {},
                "docker_swarm",
                {"stacks.preview": {}, "stacks.deploy": {}},
            ),
            "other": ({"label": "Other"}, {}, "docker_standalone", {}),
        }
        with patch.object(dashboard, "targets", fixture):
            reader = self.create_token(["workload_read"], targets=["allowed"])["token"]
            deployer = self.create_token(
                ["workload_read", "workload_deploy"], targets=["allowed"]
            )["token"]
            self.assertEqual(
                [
                    row["id"]
                    for row in self.tool("workload_targets", token=reader)[
                        "structuredContent"
                    ]["targets"]
                ],
                ["allowed"],
            )
            for token, expected in ((reader, []), (deployer, ["stack"])):
                targets = self.tool("workload_targets", token=token)["structuredContent"]["targets"]
                self.assertEqual(targets[0]["deployment"], expected)
            for name, arguments in (
                ("configuration_read", {}),
                ("workload_inventory", {"target": "other", "kind": "containers"}),
                (
                    "deployment_preview",
                    {"target": "allowed", "kind": "stack", "name": "fixture"},
                ),
            ):
                self.assertTrue(self.tool(name, arguments, token=reader)["isError"])
            self.assertTrue(
                self.tool(
                    "deployment_apply", {"review_id": "invented"}, token=deployer
                )["isError"]
            )
            combined = self.create_token(
                ["read", "configure", "activate", "workload_read", "workload_deploy"],
                targets=["allowed"],
            )["token"]
            tools = self.rpc("tools/list", token=combined).json["result"]["tools"]
            self.assertTrue(
                {
                    "configuration_review",
                    "configuration_save",
                    "configuration_activate",
                    "deployment_apply",
                    "workload_inventory",
                }
                <= {tool["name"] for tool in tools}
            )
            self.assertFalse(self.tool("configuration_read", token=combined)["isError"])
            self.assertTrue(
                self.tool(
                    "workload_inventory",
                    {"target": "other", "kind": "containers"},
                    token=combined,
                )["isError"]
            )
            fixture["allowed"][0]["socket"] = "/changed.sock"
            self.assertEqual(
                self.tool("workload_targets", token=reader)["structuredContent"][
                    "targets"
                ],
                [],
            )
            self.assertEqual(
                self.tool("workload_targets", token=combined)["structuredContent"][
                    "targets"
                ],
                [],
            )
            self.assertFalse(
                self.tool("configuration_guidance", token=combined)["isError"]
            )
            issued = self.create_token(["read", "workload_read"], targets=["allowed"])
            self.assertTrue(
                self.tool(
                    "deployment_apply", {"review_id": "unknown"}, token=issued["token"]
                )["isError"]
            )
            revoked = self.client.delete(
                "/api/v1/settings/mcp/tokens/" + issued["id"], headers=self.headers
            )
            self.assertEqual(revoked.status_code, 200)
            self.assertEqual(
                self.rpc("tools/list", token=issued["token"]).status_code, 401
            )

    def test_deployment_review_is_one_use_and_bound_to_token(self):
        operations = {"stacks.preview": {}, "stacks.deploy": {}}
        fixture = {"target": ({"label": "Fixture"}, {}, "docker_swarm", operations)}
        dashboard = server.DASHBOARD
        with (
            patch.object(dashboard, "targets", fixture),
            patch.object(dashboard, "run") as run,
        ):
            run.side_effect = [
                {
                    "yaml": "services: {}",
                    "digest": "fixture-digest",
                    "commit": "fixture-commit",
                },
                {"run_id": "fixture-run", "status": "running"},
            ]
            scopes = ["workload_read", "workload_deploy"]
            owner = self.create_token(scopes, targets=["target"])["token"]
            other = self.create_token(scopes, targets=["target"])["token"]
            review = self.tool(
                "deployment_preview",
                {
                    "target": "target",
                    "kind": "stack",
                    "name": "fixture",
                },
                token=owner,
            )["structuredContent"]
            args = {"review_id": review["review_id"]}
            self.assertTrue(self.tool("deployment_apply", args, token=other)["isError"])
            self.assertFalse(
                self.tool("deployment_apply", args, token=owner)["isError"]
            )
            self.assertTrue(self.tool("deployment_apply", args, token=owner)["isError"])
            run.assert_called_with(
                "target",
                "stacks.deploy",
                {
                    "name": "fixture",
                    "digest": "fixture-digest",
                    "commit": "fixture-commit",
                    "mode": "update",
                },
            )
            self.assertEqual(run.call_count, 2)
            run.side_effect = None
            run.return_value = {"yaml": "services: {}", "digest": "expired"}
            with patch("backend.mcp.workloads.REVIEW_TTL", -1):
                expired = self.tool(
                    "deployment_preview",
                    {"target": "target", "kind": "stack", "name": "fixture"},
                    token=owner,
                )["structuredContent"]
            self.assertTrue(
                self.tool(
                    "deployment_apply", {"review_id": expired["review_id"]}, token=owner
                )["isError"]
            )
            self.assertEqual(run.call_count, 3)

    def test_service_and_configured_operation_grants(self):
        dashboard = server.DASHBOARD
        operations = {
            "swarm.services.scale": {
                "inputs": {
                    "id": {"type": "string"},
                    "replicas": {"type": "integer"},
                    "version": {"type": "integer"},
                }
            },
            "swarm.nodes.list": {},
        }
        fixture = {"target": ({"label": "Fixture"}, {}, "docker_swarm", operations)}
        with (
            patch.object(dashboard, "targets", fixture),
            patch.object(dashboard, "run") as run,
        ):
            run.side_effect = [
                {
                    "ID": "service",
                    "Version": {"Index": 42},
                    "Spec": {
                        "Name": "fixture",
                        "Mode": {"Replicated": {"Replicas": 1}},
                    },
                },
                {"ok": True},
                [],
            ]
            owner = self.create_token(
                ["workload_read", "service_scale", "operation:swarm.nodes.list"],
                targets=["target"],
            )["token"]
            params = {"target": "target", "id": "service", "action": "restart"}
            self.assertTrue(
                self.tool("service_preview", params, token=owner)["isError"]
            )
            params.update(action="scale", replicas=3)
            review = self.tool("service_preview", params, token=owner)[
                "structuredContent"
            ]
            args = {"review_id": review["review_id"]}
            self.assertFalse(self.tool("operation_apply", args, token=owner)["isError"])
            run.assert_called_with(
                "target",
                "swarm.services.scale",
                {"id": "service", "version": 42, "replicas": 3},
            )
            self.assertTrue(self.tool("operation_apply", args, token=owner)["isError"])
            params = {"target": "target", "operation": "swarm.services.scale"}
            self.assertTrue(
                self.tool("operation_preview", params, token=owner)["isError"]
            )
            params["operation"] = "swarm.nodes.list"
            self.assertTrue(
                self.tool(
                    "operation_preview",
                    {**params, "inputs": {"unknown": True}},
                    token=owner,
                )["isError"]
            )
            review = self.tool("operation_preview", params, token=owner)[
                "structuredContent"
            ]
            self.assertFalse(
                self.tool(
                    "operation_apply", {"review_id": review["review_id"]}, token=owner
                )["isError"]
            )
            run.assert_called_with("target", "swarm.nodes.list", {})


class MCPResourceTests(unittest.TestCase):
    def test_all_guides_and_shared_examples_exist(self):
        for resource in resources():
            text, mime = read_resource(resource["uri"])
            self.assertTrue(text)
            self.assertEqual(mime, resource["mimeType"])
