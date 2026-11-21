import base64
import json
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from backend.adapter_registry import discover
from backend.configuration_store import FileSettings, GitHubSettings, SwarmSettings
from backend.dashboard_core import Dashboard
from backend.errors import OperationError
from backend.server import load_dashboard

ROOT = Path(__file__).resolve().parents[2]


class Adapters(unittest.TestCase):
    def test_standalone_actions_use_non_force_docker_requests(self):
        calls = []
        registry = discover([ROOT / "backend" / "adapters"], {
            "docker_request": lambda *args, **kwargs: calls.append((args, kwargs)),
        })
        dashboard = Dashboard({"targets": {"local": {
            "connection": "docker_socket", "socket": "/tmp/docker.sock",
            "features": ["containers", "images", "networks"],
        }}}, registry)
        dashboard.run("local", "images.remove", {"id": "sha256:" + "a" * 64})
        self.assertEqual(calls[-1][0][0], "/images/sha256%3A" + "a" * 64 + "?force=false")
        dashboard.run("local", "containers.remove", {"id": "a" * 64})
        self.assertEqual(calls[-1][0][1], "DELETE")
        self.assertIn("force=false&v=false", calls[-1][0][0])
        dashboard.run("local", "containers.stop", {"id": "a" * 64})
        self.assertTrue(calls[-1][0][0].endswith("/stop?t=10"))
        with self.assertRaises(OperationError):
            dashboard.run("local", "networks.remove", {"id": "../other"})

    def test_drop_in_adapter_registers_operation_without_core_edits(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory) / "custom"
            folder.mkdir()
            (folder / "adapter.yaml").write_text(
                "id: custom\napi_version: 1\nentrypoint: adapter.py:register\noperations: [ops.yaml]\nfeatures: [views.yaml]\n"
            )
            (folder / "adapter.py").write_text("""
def register(registry, services):
    registry.connection("custom", lambda value: value["prefix"], lambda _: "custom")
    registry.executor("custom.echo", "custom", lambda binding, schema: None,
                      lambda target, binding, inputs: target + inputs["value"])
""")
            (folder / "ops.yaml").write_text("""operations:
  echo:
    bindings:
      custom: {executor: custom.echo, inputs: {value: {type: string}}}
""")
            (folder / "views.yaml").write_text("features: {echo: {title: Echo, operation: echo}}")
            dashboard = Dashboard({"targets": {"local": {"connection": "custom", "prefix": "test:", "features": ["echo"]}}},
                                  discover([Path(directory)], {}))
            self.assertEqual(dashboard.run("local", "echo", {"value": "hello"}), "test:hello")
            with self.assertRaises(OperationError):
                dashboard.run("local", "echo", {"value": "hello", "url": "http://elsewhere"})
            with self.assertRaises(OperationError):
                dashboard.run("local", "unregistered", {})

    def test_http_encodes_inputs_and_uses_configured_origin(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"path": self.path}).encode())

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as upstream:
            thread = Thread(target=upstream.serve_forever, daemon=True)
            thread.start()
            try:
                config = {
                    "targets": {"http": {"connection": "http", "base_url": f"http://127.0.0.1:{upstream.server_port}",
                                         "features": ["probe"]}},
                    "features": {"probe": {"title": "Probe", "operation": "probe"}},
                    "operations": {"probe": {"bindings": {"http": {
                        "executor": "http.request", "path": "/items/{item}", "query": {"item": "{item}"},
                        "inputs": {"item": {"type": "string"}},
                    }}}},
                }
                dashboard = Dashboard(config, discover([ROOT / "backend" / "adapters"], {}))
                self.assertEqual(dashboard.run("http", "probe", {"item": "a/b"}), {"path": "/items/a%2Fb?item=a%2Fb"})
            finally:
                upstream.shutdown()
                thread.join()

    def test_swarm_fanout_preserves_node_ownership_and_partial_failures(self):
        a, b = "a" * 25, "b" * 25
        responses = {"/info": {"Swarm": {"ControlAvailable": True}}, "/nodes": [
            {"ID": a, "Description": {"Hostname": "one"}}, {"ID": b, "Description": {"Hostname": "two"}}
        ]}

        def worker(call, target, node, binding, command):
            self.assertEqual(command[-1], "volumes")
            if node == b:
                raise OperationError("Unavailable.", 409)
            return {"items": [{"name": "data"}]}

        registry = discover([ROOT / "backend" / "adapters"], {"docker_request": lambda path, *args, **kwargs: responses[path], "swarm_exec": worker})
        config = {"targets": {"swarm": {"connection": "docker_socket", "socket": "/tmp/docker.sock", "swarm": True,
                                       "features": ["volumes", "host_metrics"]}}}
        registry.features["host_metrics"].pop("manual")
        dashboard = Dashboard(config, registry)
        nodes = dashboard.run("swarm", "volumes.list", {"node_id": "all"})["nodes"]
        self.assertEqual(nodes[0]["result"]["items"][0]["node_id"], a)
        self.assertEqual(nodes[1]["error"], "Unavailable.")
        self.assertTrue(dashboard.public()["targets"][0]["features"][1]["manual"])
        with self.assertRaises(OperationError):
            dashboard.run("swarm", "volumes.remove", {"node_id": "all", "name": "data"})


class Settings(unittest.TestCase):
    def setUp(self):
        file = ROOT / "dashboard.example.yaml"
        self.original = file.read_text()
        self.updated = self.original.replace("Local Docker", "Updated Docker")
        self.dashboard = load_dashboard(file)

    def test_file_revision_and_backup(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "dashboard.yaml"
            file.write_text(self.original)
            store = FileSettings(file, True)
            revision = store.read()["revision"]
            dashboard, saved = store.write(self.updated, revision, self.dashboard)
            self.assertEqual(dashboard.public()["targets"][0]["label"], "Updated Docker")
            self.assertEqual(file.with_suffix(".yaml.previous").read_text(), self.original)
            with self.assertRaises(OperationError):
                store.write(self.original, revision, dashboard)
            with self.assertRaises(OperationError):
                store.write(self.original + "\noperations: {}\n", saved["revision"], dashboard)

    def test_swarm_changes_only_versioned_config_mount(self):
        config = {"ID": "old", "Spec": {"Name": "dashboard", "Data": base64.b64encode(self.original.encode()).decode()}}
        service = {"ID": "app", "Version": {"Index": 7}, "Spec": {"TaskTemplate": {"ContainerSpec": {
            "Image": "dashboard:latest", "Configs": [{"ConfigID": "old", "File": {"Name": "/dashboard.yaml"}}]}}}}
        def respond(path, method="GET", body=None):
            return {"/services/app": service, "/configs/old": config, "/configs/create": {"ID": "new"}}.get(path)

        from unittest.mock import Mock
        call = Mock(side_effect=respond)
        store = SwarmSettings("/dashboard.yaml", call, "app", "/dashboard.yaml")
        _, result = store.write(self.updated, "7:old", self.dashboard)
        self.assertIn("redeploy", result["message"])
        self.assertEqual(call.call_args.args[:2], ("/services/app/update?version=7", "POST"))
        container = call.call_args.args[2]["TaskTemplate"]["ContainerSpec"]
        self.assertEqual(container["Image"], "dashboard:latest")
        self.assertEqual(container["Configs"][0]["ConfigID"], "new")

    def test_git_branches_from_reviewed_revision(self):
        store = GitHubSettings("/dashboard.yaml", "owner/repo", "main", "dashboard.yaml", "test")
        with patch.object(store, "snapshot", return_value=("commit", "blob", self.original)), patch.object(store, "github", side_effect=[
            {}, {}, {"number": 5, "html_url": "https://github.com/owner/repo/pull/5"}
        ]) as github:
            _, result = store.write(self.updated, "commit:blob", self.dashboard)
            self.assertIn("/pull/5", result["url"])
            self.assertEqual(github.call_args_list[0].args[2]["sha"], "commit")
            self.assertEqual(github.call_args_list[1].args[2]["sha"], "blob")
            self.assertEqual(github.call_args_list[2].args[2]["base"], "main")
