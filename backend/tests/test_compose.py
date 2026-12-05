import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from backend.adapter_registry import discover
from backend.adapters.docker import compose
from backend.configuration_types import load_yaml
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError

ROOT = Path(__file__).resolve().parents[2]
ADAPTER = ROOT / "backend" / "adapters" / "docker"
YAML = "services:\n  web:\n    image: nginx:alpine\n"
RESOLVED = "name: web\nservices:\n  web:\n    image: nginx:alpine\n    environment:\n      PASSWORD: full-secret-value\n"


class ComposeTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {"DECLARACK_DATA": self.temp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.cli = patch.object(compose, "run", return_value=RESOLVED).start()
        self.addCleanup(patch.stopall)
        self.docker = Mock(side_effect=lambda path, **kwargs: {"Volumes": []} if path.startswith("/volumes?") else [])
        self.workflow = compose.Compose({"docker_request": self.docker})
        self.target = {"socket": "/tmp/mock.sock", "_storage": "local"}

    def execute(self, action, **inputs):
        return self.workflow.execute(self.target, action, inputs)

    def save(self, name="web"):
        return self.execute("save", name=name, type="inline", yaml=YAML)

    def review(self):
        self.save()
        return self.execute("preview", name="web")["digest"]

    def test_inline_persistence_is_under_target_namespace_and_unmasked(self):
        self.save()
        base = Path(self.temp.name) / "targets/local/compose/web"
        self.assertEqual((base / "compose.yaml").read_text(), YAML)
        self.assertEqual(self.workflow.source_store(self.target).get_json("web")["yaml"], YAML)
        preview = self.execute("preview", name="web")
        self.assertEqual(preview["yaml"], RESOLVED)
        self.assertIn("full-secret-value", preview["yaml"])
        self.assertIn("--file", self.cli.call_args.args[0])
        other = {**self.target, "_storage": "other"}
        with self.assertRaises(OperationError):
            self.workflow.execute(other, "preview", {"name": "web"})
        legacy = {**self.target, "_storage": None}
        self.assertEqual(self.workflow.storage(legacy), Path(self.temp.name).resolve() / "compose")
        self.assertEqual((base / "compose.yaml").stat().st_mode & 0o777, 0o600)
        (base / "compose.yaml").unlink()
        self.assertEqual(self.workflow.location(self.target,"web",self.workflow.source(self.target,"web")).read_text(),YAML)

    def test_discovery_all_json_does_not_read_host_config_paths(self):
        self.cli.return_value = json.dumps([{"Name": "web", "Status": "exited(1)", "ConfigFiles": "/host/private/compose.yml"}])
        result = self.execute("list")["items"][0]
        self.assertFalse(result["saved"])
        self.assertEqual(result["managementStatus"], "Discovered only")
        self.assertEqual(result["type"], "unavailable")
        self.assertEqual(self.cli.call_args.args[0][-5:], ["compose", "ls", "--all", "--format", "json"])
        inspected = self.execute("inspect", name="web")
        self.assertFalse(inspected["sourceAvailable"])
        self.assertIn("does not restart", inspected["sourceDependency"])
        self.assertIn("metadata", inspected["sourceAvailability"])
        with self.assertRaisesRegex(OperationError, "Source unavailable"):
            self.execute("up", name="web", digest="anything")
        self.assertTrue(all(call.args[0][-1] == "json" for call in self.cli.call_args_list))

    def test_label_fallback_includes_stopped_and_retained_resources(self):
        self.cli.side_effect = OperationError("Compose not installed")
        def response(path, **kwargs):
            self.assertEqual(kwargs["socket_path"], "/tmp/mock.sock")
            filters = json.loads(parse_qs(urlsplit(path).query)["filters"][0])
            self.assertEqual(filters, {"label": [compose.PROJECT]})
            if path.startswith("/containers"):
                self.assertEqual(parse_qs(urlsplit(path).query)["all"], ["true"])
                return [{"Labels": {compose.PROJECT: "web", compose.PROJECT + ".config_files": "/host/file"}, "State": "exited"}]
            if path.startswith("/networks"):
                return [{"Labels": {compose.PROJECT: "retained-network"}}]
            return {"Volumes": [{"Labels": {compose.PROJECT: "retained-volume"}}]}
        self.docker.side_effect = response
        result = self.execute("list")
        self.assertEqual([row["name"] for row in result["items"]], ["retained-network", "retained-volume", "web"])
        self.assertIn("labels", result["warning"])
        self.assertEqual(result["items"][-1]["configFiles"], "/host/file")

    def test_malformed_cli_inventory_falls_back(self):
        for value in ("bad-json", "{}", '[{"Status":"running"}]'):
            self.cli.return_value = value
            self.assertIn("labels", self.execute("list")["warning"])

    def test_saved_only_projects_are_listed_after_down(self):
        self.save()
        self.cli.return_value = "[]"
        row = self.execute("list")["items"][0]
        self.assertTrue(row["saved"])
        self.assertEqual(row["managementStatus"], "Managed by Declarack")
        self.assertFalse(row["discovered"])
        self.assertEqual(row["status"], "not discovered")

    def test_registering_inline_source_does_not_change_docker_resources(self):
        self.save()
        self.cli.assert_not_called()
        self.docker.assert_not_called()
        self.cli.return_value = "[]"
        inspected = self.execute("inspect", name="web")
        self.assertTrue(inspected["sourceAvailable"])
        self.assertEqual(inspected["sourcePath"], "")
        self.assertIn("database", inspected["sourceDependency"])
        self.assertIn("separately", inspected["sourceDependency"])

    def test_resources_use_exact_project_label_for_all_three_types(self):
        self.execute("resources", name="web")
        self.assertEqual(self.docker.call_count, 3)
        for call in self.docker.call_args_list:
            filters = json.loads(parse_qs(urlsplit(call.args[0]).query)["filters"][0])
            self.assertEqual(filters, {"label": [compose.PROJECT + "=web"]})

    def test_mounted_folder_supports_dot_env_and_explicit_filename(self):
        root = Path(self.temp.name) / "mount"
        folder = (root / "project").resolve()
        folder.mkdir(parents=True)
        (folder / "docker-compose.yml").write_text(YAML)
        (folder / ".env").write_text("PASSWORD=full-secret-value")
        self.target["stack_root"] = str(root)
        self.execute("save", name="web", type="mountedfolder", folder="project", path="docker-compose.yml")
        self.execute("preview", name="web")
        command = self.cli.call_args.args[0]
        self.assertEqual(self.cli.call_args.kwargs["cwd"], folder)
        self.assertEqual(command[command.index("--file") + 1], str(folder / "docker-compose.yml"))
        self.assertEqual(command[command.index("--project-directory") + 1], str(folder))
        self.cli.return_value = "[]"
        inspected = self.execute("inspect", name="web")
        self.assertEqual(inspected["sourcePath"], str(folder / "docker-compose.yml"))
        self.assertTrue(inspected["sourceAvailable"])
        self.assertIn("Keep it mounted", inspected["sourceDependency"])
        (folder / "docker-compose.yml").unlink()
        inspected = self.execute("inspect", name="web")
        self.assertTrue(inspected["saved"])
        self.assertFalse(inspected["sourceAvailable"])
        self.assertEqual(inspected["sourceAvailability"], "Saved source is inaccessible")
        with self.assertRaisesRegex(OperationError, "inaccessible"):
            self.execute("preview", name="web")

    def test_stack_root_environment_fallback_and_target_override(self):
        fallback = Path(self.temp.name).resolve() / "fallback"
        override = Path(self.temp.name).resolve() / "override"
        for folder in (fallback, override):
            folder.mkdir()
            (folder / "compose.yaml").write_text(YAML)
        with patch.dict(os.environ, {"DECLARACK_STACK_ROOT": str(fallback)}):
            self.execute("save", name="web", type="mountedfolder", folder=".")
            self.execute("preview", name="web")
            self.assertEqual(self.cli.call_args.kwargs["cwd"], fallback)
            self.target["stack_root"] = str(override)
            self.execute("preview", name="web")
            self.assertEqual(self.cli.call_args.kwargs["cwd"], override)

    def test_mounted_paths_cannot_escape_root_including_symlinks(self):
        root = Path(self.temp.name) / "mount"
        root.mkdir()
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        (outside / "compose.yaml").write_text(YAML)
        (root / "link").symlink_to(outside, target_is_directory=True)
        (root / "compose.yaml").symlink_to(outside / "compose.yaml")
        self.target["stack_root"] = str(root)
        for folder, path in (("../outside", "compose.yaml"), (str(outside), "compose.yaml"), ("link", "compose.yaml"), (".", "compose.yaml"), (".", "../outside/compose.yaml")):
            with self.subTest(folder=folder, path=path), self.assertRaises(OperationError):
                self.execute("save", name="web", type="mountedfolder", folder=folder, path=path)
        self.cli.assert_not_called()

    def test_every_lifecycle_action_requires_preview_and_retains_volumes(self):
        digest = self.review()
        for action in sorted(compose.WRITES):
            with self.subTest(action=action):
                self.execute(action, name="web", digest=digest)
                command = self.cli.call_args.args[0]
                self.assertEqual(command[:4], ["docker", "--host", "unix:///tmp/mock.sock", "compose"])
                self.assertIn(action, command)
                self.assertEqual(command[command.index("--file") + 1], "-")
                self.assertEqual(self.cli.call_args.kwargs["script"], RESOLVED.encode())
                self.assertNotIn("--volumes", command)
                self.assertNotIn("-v", command)
                self.assertNotIn("--remove-orphans", command)
        self.assertTrue(self.workflow.source_store(self.target).get_json("web"))

    def test_source_and_environment_changes_reject_stale_preview(self):
        digest = self.review()
        self.cli.return_value = RESOLVED.replace("full-secret-value", "changed-env")
        with self.assertRaisesRegex(OperationError, "Preview again"):
            self.execute("up", name="web", digest=digest)
        self.assertEqual(self.cli.call_args.args[0][-1], "config")
        for action in compose.WRITES:
            with self.assertRaises(OperationError):
                self.execute(action, name="web")

    def test_remove_orphans_is_explicit_and_only_for_up_and_down(self):
        digest = self.review()
        for action in ("up", "down"):
            self.execute(action, name="web", digest=digest, remove_orphans=True)
            self.assertIn("--remove-orphans", self.cli.call_args.args[0])
        with self.assertRaises(OperationError):
            self.execute("stop", name="web", digest=digest, remove_orphans=True)
        with self.assertRaises(OperationError):
            self.execute("down", name="web", digest=digest, remove_orphans="true")

    def test_validation_failure_does_not_run_lifecycle(self):
        self.save()
        self.cli.side_effect = OperationError("invalid compose")
        with self.assertRaises(OperationError):
            self.execute("up", name="web", digest="previous")
        self.assertEqual(self.cli.call_count, 1)
        self.assertEqual(self.cli.call_args.args[0][-1], "config")

    def test_validate_returns_success_without_mutation(self):
        self.save()
        result = self.execute("validate", name="web")
        self.assertIn("passed", result["output"])
        self.assertEqual(self.cli.call_args.args[0][-1], "config")

    def test_invalid_names_sources_and_demo_are_rejected(self):
        for name in ("../x", "-flag", "Upper", "", "x/y"):
            with self.assertRaises(OperationError):
                self.save(name)
        for source in ({"type": "github"}, {"type": "inline", "yaml": ""}):
            with self.assertRaises(OperationError):
                self.execute("save", name="web", **source)
        with self.assertRaises(OperationError):
            compose.Compose({"demo_mode": True}).execute(self.target, "list", {})
        with self.assertRaises(OperationError):
            self.workflow.execute({**self.target, "swarm": True}, "list", {})
        self.cli.assert_not_called()

    def test_configuration_registers_with_existing_dashboard_and_ui_contract(self):
        registry = discover([ROOT / "backend/adapters"], {"docker_request": self.docker})
        # Exercise the exact additions required in docker/adapter.py and adapter.yaml.
        if "docker.compose" not in registry.executors:
            compose.register(registry, {"docker_request": self.docker})
        for kind, filename in (("operations", "compose-operations.yaml"), ("views", "compose-views.yaml")):
            getattr(registry, kind).update(load_yaml(ADAPTER / filename)[kind])
        dashboard = Dashboard({"targets": {"local": {"connection": "docker_socket", "socket": "/tmp/mock.sock", "pages": ["compose"]}}}, registry)
        dashboard.run("local", "compose.save", {"name": "web", "type": "inline", "yaml": YAML})
        digest = dashboard.run("local", "compose.preview", {"name": "web"})["digest"]
        dashboard.run("local", "compose.up", {"name": "web", "digest": digest})
        dashboard.run("local", "compose.resources", {"name": "web"})
        feature = registry.views["compose"]
        for action in feature["workflow"]["actions"]:
            if action["operation"].split(".")[-1] in compose.WRITES:
                self.assertTrue(action.get("confirmation") or action.get("confirmation_by"))
                self.assertEqual(action["needs"], "results.preview.digest")
        for action in feature["workflow"]["actions"]:
            if action["operation"] in ("compose.up", "compose.down"):
                self.assertIn("orphan", action["confirmation_by"]["choices"]["true"])
        with self.assertRaises(OperationError):
            dashboard.run("local", "compose.down", {"name": "web", "digest": digest, "volumes": True})
        with self.assertRaises(ConfigError):
            compose.register(type("Registry", (), {"executor": lambda _, n, c, validate, execute: validate({"action": "bad"}, {})})(), {})


class CommandTests(unittest.TestCase):
    def test_run_keeps_stderr_diagnostics_out_of_yaml(self):
        # Mock subprocess itself; never launch a Docker executable.
        def fake(command, **kwargs):
            kwargs["stdout"].write(b"services: {}\n")
            kwargs["stderr"].write(b"warning: optional variable unset\n")
            return Mock(returncode=0)
        with patch.object(compose.subprocess, "run", side_effect=fake):
            self.assertEqual(compose.run(["mock-docker"]), "services: {}\n")
        def failure(command, **kwargs):
            kwargs["stderr"].write(b"invalid compose source")
            return Mock(returncode=1)
        with patch.object(compose.subprocess, "run", side_effect=failure), self.assertRaisesRegex(OperationError, "invalid compose source"):
            compose.run(["mock-docker"])

    def test_run_bounds_output_and_handles_unavailable_cli_and_timeout(self):
        def large(command, **kwargs):
            kwargs["stdout"].write(b"x" * (compose.MAX_OUTPUT + 1))
            return Mock(returncode=0)
        for effect in (large, FileNotFoundError(), compose.subprocess.TimeoutExpired("mock", 1)):
            with patch.object(compose.subprocess, "run", side_effect=effect), self.assertRaises(OperationError):
                compose.run(["mock-docker"])


class HostComposeFiles(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'host'
        self.root.mkdir()
        self.path = self.root / 'srv/app/compose.yaml'
        self.path.parent.mkdir(parents=True)
        self.path.write_text(YAML)
        self.target = {'socket':'/tmp/mock.sock', 'host_root':str(self.root), '_storage':'host-test'}
        self.workflow = compose.Compose({'docker_request':Mock()})
        self.cli = patch.object(compose, 'run', return_value=json.dumps([
            {'Name':'web','Status':'running(1)','ConfigFiles':'/srv/app/compose.yaml,/srv/app/missing.yaml'}])).start()
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {'DECLARACK_DATA': str(Path(self.temp.name)/'data')}).start()

    def test_discovery_checks_metadata_without_reading_or_saving_sources(self):
        with patch.object(self.workflow, 'read_host_file') as read:
            entry = self.workflow.execute(self.target, 'inspect', {'name':'web'})
        self.assertTrue(entry['hostFilesConfigured'])
        self.assertEqual([record['available'] for record in entry['hostFiles']], [True,False])
        self.assertFalse(entry['saved'])
        self.assertFalse(entry['sourceAvailable'])
        read.assert_not_called()
        self.assertFalse(self.workflow.storage(self.target).exists())

    def test_reads_existing_files_and_reports_missing_without_modifying_project(self):
        result = self.workflow.execute(self.target, 'host_source', {'name':'web'})
        self.assertEqual(result['files'][0]['yaml'], YAML)
        self.assertFalse(result['files'][1]['available'])
        self.assertIn('Missing',result['yaml'])
        self.assertEqual(self.path.read_text(),YAML)
        self.assertEqual(len(self.cli.call_args_list),1)
        self.assertIn('ls',self.cli.call_args.args[0])

    def test_path_escape_and_nonregular_files_are_unavailable(self):
        outside = Path(self.temp.name)/'outside.yaml'; outside.write_text('private')
        (self.root/'escape.yaml').symlink_to(outside)
        result=self.workflow.host_files(self.target,'/escape.yaml,/srv/../outside.yaml,/srv/app')
        self.assertTrue(all(not record['available'] for record in result))

    def test_large_and_invalid_utf8_files_have_explicit_errors(self):
        self.path.write_bytes(b'x'*(512*1024+1))
        result=self.workflow.host_source(self.target,'web')
        self.assertIn('512 KiB',result['files'][0]['error'])
        self.path.write_bytes(b'\xff\xfe')
        result=self.workflow.host_source(self.target,'web')
        self.assertFalse(result['files'][0]['available'])

    def test_remote_targets_require_an_explicit_target_mount(self):
        with patch.dict(os.environ, {'DECLARACK_COMPOSE_HOST_ROOT':str(self.root)}):
            self.assertIsNone(self.workflow.host_root({'ssh_tunnel':object()}))
            self.assertEqual(self.workflow.host_root({'ssh_tunnel':object(),'host_root':str(self.root)}),self.root.resolve())


if __name__ == "__main__":
    unittest.main()
