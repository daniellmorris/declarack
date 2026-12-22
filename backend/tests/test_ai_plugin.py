"""Shared plugin packaging and a real stdio/HTTP connector with private credentials."""

import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins/declarack"
SCRIPT = PLUGIN / "scripts/mcp.py"
SPEC = importlib.util.spec_from_file_location("declarack_client_connector", SCRIPT)
connector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(connector)


class PluginPackage(unittest.TestCase):
    def test_native_manifests_use_one_connector_and_shared_skill_tree(self):
        portable = json.loads((PLUGIN / "plugin.json").read_text())
        codex = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text())
        claude = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())
        for value in (codex, claude):
            self.assertEqual(value["name"], portable["name"])
            self.assertEqual(value["version"], portable["version"])
        entries = [
            json.loads((PLUGIN / name).read_text())["mcpServers"]["declarack"]
            for name in ("mcp.json", ".mcp.json")
        ]
        resolved = [
            (
                PLUGIN
                / e.get("cwd", ".")
                / Path(
                    e["args"][0]
                    .replace("${PLUGIN_ROOT}", str(PLUGIN))
                    .replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN))
                )
            ).resolve()
            for e in entries
        ]
        self.assertEqual(resolved, [SCRIPT, SCRIPT])
        self.assertTrue(all(e["command"] == "python3" for e in entries))
        self.assertTrue(all("env" not in e and "headers" not in e for e in entries))
        self.assertEqual(
            {p.name for p in (PLUGIN / "skills").iterdir()},
            {"declarack-connect", "declarack-configure", "declarack-workloads"},
        )
        for path in (PLUGIN / "skills").glob("*/SKILL.md"):
            self.assertTrue((path.parent / "../../scripts/mcp.py").resolve().is_file())
        for file in (
            ".agents/plugins/marketplace.json",
            ".claude-plugin/marketplace.json",
        ):
            marketplace = json.loads((ROOT / file).read_text())
            self.assertEqual(marketplace["name"], "declarack-plugins")
            entry = marketplace["plugins"][0]
            source = entry["source"]
            relative = source["path"] if isinstance(source, dict) else source
            self.assertEqual((ROOT / relative).resolve(), PLUGIN)
            if "version" in entry:
                self.assertEqual(entry["version"], portable["version"])
        self.assertEqual(
            (PLUGIN / "LICENSE").read_text(), (ROOT / "LICENSE").read_text()
        )


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "private" / "mcp.json"
        self.environment = {**os.environ, "DECLARACK_MCP_CONFIG": str(self.path)}
        self.records = []
        self.mode = "normal"
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.records.append((body, self.headers.get("Authorization")))
                status = 200
                headers = {}
                if owner.mode == "redirect":
                    status, data = 302, b""
                    headers["Location"] = "/stolen"
                elif owner.mode == "unauthorized":
                    status, data = 401, b"fixture-secret-do-not-print"
                elif owner.mode == "html":
                    data = b"<html>Proxy sign in</html>"
                elif "id" not in body:
                    status, data = 202, b""
                else:
                    result = (
                        {
                            "protocolVersion": "2025-11-25",
                            "serverInfo": {"name": "Fixture", "version": "1"},
                            "capabilities": {},
                        }
                        if body["method"] == "initialize"
                        else {"received": body["method"]}
                    )
                    if owner.mode == "permissions":
                        if body["method"] == "tools/list":
                            result = {"tools": [{"name": name} for name in (
                                "configuration_read", "configuration_review",
                                "configuration_save", "workload_targets",
                            )]}
                        elif body["method"] == "tools/call":
                            assert body["params"]["name"] == "workload_targets"
                            result = {"structuredContent": {"targets": [{
                                "id": "fixture",
                                "inventory": ["containers"],
                                "deployment": ["stack"],
                            }]}}
                    data = json.dumps(
                        {"jsonrpc": "2.0", "id": body["id"], "result": result}
                    ).encode()
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header(
                    "Content-Type",
                    "text/html" if owner.mode == "html" else "application/json",
                )
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.thread.join, 3)
        self.addCleanup(self.http.shutdown)
        self.url = f"http://127.0.0.1:{self.http.server_port}/mcp"
        with patch.dict(os.environ, self.environment):
            connector.save({"url": self.url, "token": "fixture-secret-do-not-print"})

    def run_connector(self, messages, *arguments):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *arguments],
            input="".join(json.dumps(m) + "\n" for m in messages),
            text=True,
            capture_output=True,
            env=self.environment,
            timeout=10,
        )

    def test_stdio_forwards_auth_and_notifications_without_extra_output(self):
        result = self.run_connector(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            ]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([r["id"] for r in responses], [1, 2])
        self.assertEqual(responses[1]["result"]["received"], "tools/list")
        self.assertEqual(len(self.records), 3)
        self.assertTrue(
            all(
                auth == "Bearer fixture-secret-do-not-print" for _, auth in self.records
            )
        )
        self.assertNotIn("fixture-secret-do-not-print", result.stdout + result.stderr)

    def test_http_errors_do_not_leak_upstream_credentials_and_redirects_are_rejected(
        self,
    ):
        for mode in ("unauthorized", "redirect", "html"):
            self.mode = mode
            before = len(self.records)
            result = self.run_connector([{"jsonrpc": "2.0", "id": 7, "method": "ping"}])
            self.assertIn("error", json.loads(result.stdout))
            self.assertNotIn(
                "fixture-secret-do-not-print", result.stdout + result.stderr
            )
            self.assertEqual(
                len(self.records),
                before + 1,
                "Redirect must never cause another authenticated request",
            )

    def test_private_storage_rotation_missing_config_and_check(self):
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        with patch.dict(os.environ, self.environment):
            connector.save({"url": self.url, "token": "replacement-token"})
            self.assertEqual(connector.load()["token"], "replacement-token")
        self.mode = "permissions"
        result = self.run_connector([], "check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Configuration permissions: read, review, save\n", result.stdout)
        self.assertIn("Workload target fixture:", result.stdout)
        self.assertIn("Inspect: containers", result.stdout)
        self.assertIn("Deploy: none", result.stdout)
        self.assertNotIn("replacement-token", result.stdout + result.stderr)
        self.assertEqual(
            [request["method"] for request, _ in self.records],
            ["initialize", "tools/list", "tools/call"],
        )
        self.assertTrue(all(auth == "Bearer replacement-token" for _, auth in self.records))
        self.path.unlink()
        result = self.run_connector(
            [{"jsonrpc": "2.0", "id": 1, "method": "initialize"}]
        )
        self.assertIn("error", json.loads(result.stdout))
        self.assertEqual(len(self.records), 3)

    @unittest.skipIf(os.name == "nt", "POSIX mode enforcement")
    def test_world_readable_credentials_are_rejected_before_network_access(self):
        self.path.chmod(0o644)
        result = self.run_connector([{"jsonrpc": "2.0", "id": 1, "method": "ping"}])
        self.assertIn("chmod 600", json.loads(result.stdout)["error"]["message"])
        self.assertEqual(self.records, [])

    def test_invalid_config_urls_and_noninteractive_setup_are_rejected(self):
        for url in (
            "http://server.example/mcp",
            "https://user:password@server.example/mcp",
            "https://server.example/mcp?token=secret",
            "https://server.example/mcp#token",
            "https://server.example/api/v1/settings",
            "file:///etc/passwd",
        ):
            with self.assertRaises(connector.ConnectionError):
                connector.validate({"url": url, "token": "secret"})
        result = self.run_connector([], "configure", "--url", self.url)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.records, [])

    def test_interactive_configuration_never_echoes_token(self):
        import io
        from argparse import Namespace

        with (
            patch.dict(os.environ, self.environment),
            patch("sys.stdin.isatty", return_value=True),
            patch.object(connector.getpass, "getpass", return_value="new-hidden-token"),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            connector.configure(Namespace(url=self.url, ca_file=None))
            self.assertNotIn("new-hidden-token", output.getvalue())
            self.assertEqual(connector.load()["token"], "new-hidden-token")

    def test_invalid_line_does_not_prevent_subsequent_valid_rpc(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            input="not-json\n"
            + json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"})
            + "\n",
            text=True,
            capture_output=True,
            env=self.environment,
            timeout=10,
        )
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(responses[0]["error"]["code"], -32700)
        self.assertEqual(responses[1]["id"], 9)
