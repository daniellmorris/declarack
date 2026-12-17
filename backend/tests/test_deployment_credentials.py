"""Registry isolation, source credential scoping, and worker auth forwarding."""

import base64
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from backend import server
from backend.adapters.docker.credentials import (
    docker_config,
    prepare_credentials,
    registry_auth,
)
from backend.credentials import Credentials
from backend.errors import ConfigError, OperationError
from backend.sources.git import definition


class DeploymentCredentialTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.password = self.root / "registry-password"
        self.password.write_text("test-token\n")
        self.target = self.registry_target('ghcr.io')

    def registry_target(self,host):
        return prepare_credentials({'_credentials':Credentials({'registry':{'type':'basic','username':'example','password':{'file':str(self.password)}}}), 'registry_credentials':{host:'registry'}})

    def test_temporary_registry_config_is_private_rotatable_and_removed(self):
        with docker_config(self.target) as directory:
            path = Path(directory) / "config.json"
            data = json.loads(path.read_text())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                base64.b64decode(data["auths"]["ghcr.io"]["auth"]),
                b"example:test-token",
            )
        self.assertFalse(path.exists())
        self.password.write_text("rotated")
        with docker_config(self.target) as directory:
            self.assertIn(
                "rotated",
                base64.b64decode(
                    json.loads((Path(directory) / "config.json").read_text())["auths"][
                        "ghcr.io"
                    ]["auth"]
                ).decode(),
            )
        with docker_config({}) as directory:
            self.assertEqual(directory, "/etc/declarack/docker")

    def test_compose_preserves_user_plugin_without_copying_default_auth(self):
        plugin = self.root / "cli-plugins" / "docker-compose"
        plugin.parent.mkdir()
        plugin.write_text("#!/bin/sh\n")
        plugin.chmod(0o700)
        (self.root / "config.json").write_text('{"credsStore":"desktop"}')
        with patch.dict(os.environ, {"DOCKER_CONFIG": str(self.root)}):
            with docker_config(self.target, compose=True) as directory:
                config = Path(directory)
                self.assertEqual(
                    (config / "cli-plugins" / "docker-compose").resolve(), plugin.resolve()
                )
                self.assertNotIn("credsStore", json.loads((config / "config.json").read_text()))
            self.assertFalse(config.exists())

    def test_image_auth_matches_registry_only_and_dockerhub_aliases(self):
        auth = json.loads(
            base64.urlsafe_b64decode(
                registry_auth(self.target, "ghcr.io/example/app@sha256:abc")
            )
        )
        self.assertEqual(auth["password"], "test-token")
        self.assertIsNone(
            registry_auth(self.target, "registry.example.com/example/app")
        )
        target = self.registry_target('docker.io')
        self.assertIsNotNone(registry_auth(target, "alpine:latest"))

    def test_target_auth_does_not_leak_between_configs_or_on_failure(self):
        with (
            docker_config(self.target) as first,
            docker_config({**self.target, "registry_credentials": {}}) as second,
        ):
            self.assertNotEqual(first, second)
        self.password.unlink()
        with self.assertRaises(OperationError), docker_config(self.target):
            pass

    def test_invalid_registry_and_git_profiles_are_rejected(self):
        for value in ["https://ghcr.io/other", "registry.example.com/path", "bad host"]:
            with self.assertRaises(ConfigError):
                prepare_credentials(
                    {
                        "registry_credentials": {
                            value: {
                                "username": "u",
                                "password_file": str(self.password),
                            }
                        }
                    }
                )
        with self.assertRaises(ConfigError):
            prepare_credentials(
                {
                    "git_credentials": {
                        "git": {
                            "host": "example.com",
                            "username": "u",
                            "token_file": "relative",
                        }
                    }
                }
            )

    def test_git_credentials_are_bound_to_host_and_transport(self):
        profiles = {
            "private": {
                "host": "git.example.com",
                "username": "git",
                "token_file": str(self.password),
            }
        }
        source = definition(
            {
                "git_url": "https://git.example.com/team/app.git",
                "ref": "refs/heads/main",
                "credential": "private",
            },
            profiles,
        )
        self.assertEqual(source["credential"], "private")
        for url in [
            "https://other.example.com/team/app.git",
            "ssh://git@git.example.com/team/app.git",
        ]:
            with self.assertRaises(OperationError):
                definition({"git_url": url, "credential": "private"}, profiles)
        self.assertNotIn("test-token", json.dumps(source))

    def test_stack_deploy_forwards_registry_auth_and_cli_cleans_up(self):
        stack = server.runtime.stacks
        with (
            patch.object(stack.context, "current_target", Mock(get=Mock(return_value=self.target))),
            patch.object(stack, "run_cli", return_value="ok") as cli,
        ):
            stack.deploy_stack("example", "update", self.root, "services: {}")
            self.assertIn("--with-registry-auth", cli.call_args.args[0])

        def execute(command, **options):
            config = Path(options["env"]["DOCKER_CONFIG"]) / "config.json"
            self.assertTrue(config.exists())
            self.config = config
            self.assertNotIn("test-token", json.dumps(command))
            return type("Result", (), {"returncode": 0})()

        with (
            patch.object(stack.context, "current_target", Mock(get=Mock(return_value=self.target))),
            patch.object(stack.client, "manager_socket", return_value="/tmp/mock.sock"),
            patch("backend.adapters.swarm.stacks.subprocess.run", side_effect=execute),
        ):
            stack.run_cli(
                ["deploy", "--compose-file", "-", "proof"], content="services: {}"
            )
        self.assertFalse(self.config.exists())

    def test_source_metadata_retains_reference_and_target_isolation(self):
        profiles = {
            "private": {
                "host": "git.example.com",
                "username": "u",
                "token_file": str(self.password),
            }
        }
        target = {
            "socket": "/tmp/mock.sock",
            "_storage": "source-a",
            "git_credentials": profiles,
        }
        stack = server.runtime.stacks
        with (
            patch.object(stack.context, "data", self.root),
            patch.object(stack.client, "manager"),
        ):
            with stack.context.use_target(target):
                stack.save_stack(
                    "example",
                    {
                        "type": "git",
                        "git_url": "https://git.example.com/team/app.git",
                        "ref": "feature/branch",
                        "credential": "private",
                    },
                )
                source = stack.stack_sources()["items"][0]
                self.assertEqual(source["ref"], "feature/branch")
                self.assertEqual(source["credential"], "private")
                self.assertFalse(source["hasToken"])
            with stack.context.use_target({**target, "_storage": "source-b"}):
                self.assertEqual(stack.stack_sources()["items"], [])
        self.assertNotIn(
            "test-token",
            next(self.root.rglob("*.sqlite")).read_bytes().decode(errors="ignore"),
        )

    def test_service_image_updates_attach_matching_registry_auth(self):
        from backend.adapter_registry import Registry
        from backend.adapters.swarm.management import preview, register

        item = {
            "ID": "a" * 25,
            "Version": {"Index": 1},
            "Spec": {
                "Name": "demo",
                "TaskTemplate": {"ContainerSpec": {"Image": "ghcr.io/example/app:v1"}},
            },
        }
        binding = {
            "resource": "services",
            "action": "apply",
            "paths": {
                "image": {"path": "TaskTemplate.ContainerSpec.Image", "type": "string"}
            },
        }
        inputs = {
            "id": item["ID"],
            "version": 1,
            "changes": {"image": "ghcr.io/example/app:v2"},
        }
        calls = []

        def request(path, method="GET", body=None, **options):
            calls.append((path, options))
            return {"Swarm": {"ControlAvailable": True}} if path == "/info" else item

        registry = Registry()
        register(registry, {"docker_request": request})
        inputs["digest"] = preview(item, binding, inputs)["digest"]
        registry.executors["swarm.manage"].execute(
            {**self.target, "socket": "/tmp/mock.sock"}, binding, inputs
        )
        auth = json.loads(
            base64.urlsafe_b64decode(calls[-1][1]["headers"]["X-Registry-Auth"])
        )
        self.assertEqual(auth["serveraddress"], "ghcr.io")
        self.assertEqual(auth["password"], "test-token")

    def test_compose_deploy_receives_temporary_registry_auth(self):
        from backend.adapters.docker.compose import Compose

        with patch("backend.adapters.docker.compose.run", return_value="ok") as command:
            self.assertEqual(
                Compose({}).authenticated_run(self.target, ["docker", "compose", "up"]),
                "ok",
            )
            path = Path(command.call_args.kwargs["env"]["DOCKER_CONFIG"])
        self.assertFalse(path.exists())

    def test_stack_removal_does_not_require_registry_secret(self):
        self.password.unlink()
        stack = server.runtime.stacks

        def execute(command, **options):
            self.assertEqual(options["env"]["DOCKER_CONFIG"], "/etc/declarack/docker")
            return type("Result", (), {"returncode": 0})()

        with (
            patch.object(stack.context, "current_target", Mock(get=Mock(return_value=self.target))),
            patch.object(stack.client, "manager_socket", return_value="/tmp/mock.sock"),
            patch("backend.adapters.swarm.stacks.subprocess.run", side_effect=execute),
        ):
            stack.run_cli(["rm", "--detach=false", "proof"])

    def test_compose_stop_does_not_require_registry_secret(self):
        from backend.adapters.docker.compose import Compose

        self.password.unlink()
        workflow = Compose({})
        with (
            patch.dict(os.environ, {"DECLARACK_DATA": str(self.root)}),
            patch.object(
                workflow,
                "resolved",
                return_value=(self.root / "compose.yaml", "services: {}", "reviewed", None),
            ),
            patch(
                "backend.adapters.docker.compose.run", return_value="stopped"
            ) as command,
        ):
            workflow.execute(
                {**self.target, "socket": "/tmp/mock.sock"},
                "stop",
                {"name": "proof", "digest": "reviewed"},
            )
            self.assertNotIn("env", command.call_args.kwargs)
