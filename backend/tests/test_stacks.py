import unittest
from unittest.mock import patch

from backend import server
from backend.adapters.docker import node_agent
from backend.errors import OperationError


class StackRemoval(unittest.TestCase):
    def test_uses_manager_cli_without_reading_or_removing_source(self):
        with patch.multiple(server, DEMO=True, DASHBOARD=None), patch.object(server.runtime.context,"demo",False), \
             patch.object(server.runtime.client, "manager") as manager, \
             patch.object(server.runtime.stacks, "run_cli", return_value="Removing service web") as cli, \
             patch.object(server.runtime.stacks, "records") as records:
            response = server.app.test_client().post(
                "/api/stacks/frontend/remove", headers={"X-Declarack-Action": "1"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["output"], "Removing service web")
        manager.assert_called_once_with()
        cli.assert_called_once_with(["rm", "--detach=false", "frontend"])
        records.assert_not_called()

    def test_demo_never_runs_removal(self):
        with patch.multiple(server, DEMO=True, DASHBOARD=None), patch.object(server.runtime.context,"demo",True), patch.object(server.runtime.stacks, "run_cli") as cli:
            response = server.app.test_client().post(
                "/api/stacks/frontend/remove", headers={"X-Declarack-Action": "1"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Demo mode", response.json["output"])
        cli.assert_not_called()


class StackDeployModes(unittest.TestCase):
    def test_verification_waits_for_update_and_ignores_retained_services(self):
        service = {
            "Spec": {"Name": "web_app"},
            "ServiceStatus": {"RunningTasks": 1, "DesiredTasks": 1},
        }
        retained = {"Spec": {"Name": "web_retained"}, "UpdateStatus": {"State": "paused"}}
        updating = {**service, "UpdateStatus": {"State": "updating"}}
        with patch.object(server.runtime.client, "request", side_effect=[
            [updating, retained], [service, retained],
        ]) as request, patch("backend.adapters.swarm.stacks.time.sleep"):
            self.assertEqual(
                server.runtime.stacks.verify_rollout("web", ["web_app"]),
                "Stack rollout verified.",
            )
        self.assertEqual(request.call_count, 2)

    def test_verification_reports_paused_or_rolled_back_updates(self):
        for state in ("paused", "rollback_completed"):
            service = {"Spec": {"Name": "web_app"}, "UpdateStatus": {"State": state}}
            with self.subTest(state=state), patch.object(
                server.runtime.client, "request", return_value=[service]
            ), self.assertRaisesRegex(OperationError, "Inspect its tasks"):
                server.runtime.stacks.verify_rollout("web", ["web_app"])

    def test_verification_does_not_treat_missing_services_as_ready(self):
        with patch.object(server.runtime.client, "request", return_value=[]):
            with self.assertRaisesRegex(OperationError, "did not reach the desired state"):
                server.runtime.stacks.verify_rollout("web", ["web_app"], timeout=0)

    def test_verification_reports_an_image_pull_failure_for_the_desired_image(self):
        service = {
            "ID": "service-id",
            "Spec": {
                "Name": "web_app",
                "TaskTemplate": {"ContainerSpec": {"Image": "example.invalid/new"}},
            },
        }
        task = {
            "Spec": {"ContainerSpec": {"Image": "example.invalid/new"}},
            "Status": {"Err": "No such image: example.invalid/new"},
        }
        with patch.object(server.runtime.client, "request", side_effect=[[service], [task]]):
            with self.assertRaisesRegex(OperationError, "could not pull its image"):
                server.runtime.stacks.verify_rollout("web", ["web_app"], timeout=0)

    def test_update_and_prune_control_orphans(self):
        with patch.object(server.runtime.stacks, "run_cli", return_value="deployed") as cli:
            self.assertEqual(server.runtime.stacks.deploy_stack("frontend", "update", "/tmp", "yaml"), "deployed")
            self.assertNotIn("--prune", cli.call_args.args[0])
            server.runtime.stacks.deploy_stack("frontend", "prune", "/tmp", "yaml")
            self.assertIn("--prune", cli.call_args.args[0])

    def test_replace_validates_before_removing_and_deploys_reviewed_source(self):
        with patch.object(server.runtime.stacks, "run_cli", side_effect=["valid", "removed", "deployed"]) as cli:
            self.assertEqual(server.runtime.stacks.deploy_stack("frontend", "replace", "/tmp", "yaml"), "removed\ndeployed")
        self.assertEqual([call.args[0][0] for call in cli.call_args_list], ["config", "rm", "deploy"])
        self.assertEqual(cli.call_args_list[0].args[1:], ("/tmp", "yaml"))
        self.assertEqual(cli.call_args_list[2].args[1:], ("/tmp", "yaml"))

    def test_invalid_compose_does_not_remove_stack(self):
        with patch.object(server.runtime.stacks, "run_cli", side_effect=server.ApiError("Invalid Compose.", 422)) as cli:
            with self.assertRaisesRegex(server.ApiError, "Invalid Compose"):
                server.runtime.stacks.deploy_stack("frontend", "replace", "/tmp", "yaml")
        cli.assert_called_once_with(["config", "--compose-file", "-"], "/tmp", "yaml")

    def test_failed_redeploy_reports_prior_removal(self):
        with patch.object(server.runtime.stacks, "run_cli", side_effect=["valid", "removed", server.ApiError("Failed", 422)]) as cli:
            with self.assertRaisesRegex(server.ApiError, "old stack was removed"):
                server.runtime.stacks.deploy_stack("frontend", "replace", "/tmp", "yaml")
        self.assertEqual(cli.call_count, 3)

    def test_clear_volumes_runs_between_teardown_and_redeploy(self):
        calls = []
        with patch.object(server.runtime.stacks, "run_cli", side_effect=lambda args, *rest: calls.append(args[0]) or ""), \
             patch.object(server.runtime.stacks, "stack_volume_job", side_effect=lambda *args: calls.append(args[2])):
            server.runtime.stacks.deploy_stack("web", "replace", "/tmp", "yaml", {"node": [{"name": "web_data", "created": "before"}]})
        self.assertEqual(calls, ["config", "rm", "stack-volumes-remove", "deploy"])

    def test_stale_selection_is_rejected_before_teardown(self):
        selection = [{"node": "worker", "name": "web_data", "created": "before"}]
        scan = {"items": [{**selection[0], "created": "after"}], "warnings": []}
        with patch.object(server.runtime.stacks, "scan_stack_volumes", return_value=scan):
            with self.assertRaisesRegex(server.ApiError, "changed"):
                server.runtime.stacks.selected_stack_volumes("web", "yaml", selection)

    def test_only_stack_scoped_nonexternal_compose_names_are_eligible(self):
        content = """
volumes:
  data:
  external:
    external: true
  renamed:
    name: other-project-data
  explicit:
    name: web_explicit
"""
        self.assertEqual(server.runtime.stacks.reviewed_volume_names("web", content), {"web_data", "web_explicit"})

    def test_node_refuses_to_remove_recreated_volume(self):
        volume = {"Name": "web_data", "Scope": "local", "Driver": "local", "CreatedAt": "after",
                  "Labels": {"com.docker.stack.namespace": "web"}}
        with patch.object(server.runtime.client, "request", return_value=volume) as docker:
            with self.assertRaisesRegex(ValueError, "changed"):
                node_agent.stack_volumes(docker, {"stack": "web", "items": [{"name": "web_data", "created": "before"}]}, remove=True)
        docker.assert_called_once_with("/volumes/web_data")

    def test_cleanup_retries_only_in_use_and_rechecks_volume_identity(self):
        current = {"Name": "web_data", "Scope": "local", "Driver": "local", "CreatedAt": "before",
                   "Labels": {"com.docker.stack.namespace": "web"}}
        selection = {"stack": "web", "items": [{"name": "web_data", "created": "before"}]}
        outcomes = [current, server.ApiError("Volume in use", 409), current, None]
        with patch.object(server.runtime.client, "request", side_effect=outcomes) as docker, patch(
            "backend.adapters.docker.node_agent.time.sleep"
        ):
            self.assertEqual(node_agent.stack_volumes(docker, selection, remove=True), {"ok": True})
            self.assertEqual(docker.call_count, 4)

        outcomes = [current, server.ApiError("Volume in use", 409), {**current, "CreatedAt": "after"}]
        with patch.object(server.runtime.client, "request", side_effect=outcomes) as docker, patch(
            "backend.adapters.docker.node_agent.time.sleep"
        ):
            with self.assertRaisesRegex(ValueError, "changed after review"):
                node_agent.stack_volumes(docker, selection, remove=True)
            self.assertEqual(docker.call_count, 3)

    def test_discovers_only_owned_local_volumes_without_unrelated_attachments(self):
        base = {"Scope": "local", "Driver": "local", "CreatedAt": "timestamp",
                "Labels": {"com.docker.stack.namespace": "web"}}
        paths = {"/containers/json?all=true": [{"Mounts": [{"Type": "volume", "Name": "web_busy"}]}],
                 "/volumes": {"Volumes": [{"Name": "web_good", **base}, {"Name": "web_busy", **base},
                                          {"Name": "web_external", **base, "Labels": {}},
                                          {"Name": "web_shared", **base, "Options": {"type": "nfs"}}]}}
        items = node_agent.stack_volumes(paths.__getitem__, {
            "stack": "web", "service_ids": ["stack-service"], "names": ["web_good", "web_busy", "web_external", "web_shared"]
        })["items"]
        self.assertEqual(items, [{"name": "web_good", "created": "timestamp"}])


class TargetScopedStacks(unittest.TestCase):
    def test_named_sources_are_isolated_and_original_storage_is_preserved(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory, patch.multiple(server, DEMO=True, DATA=Path(directory)), patch.multiple(server.runtime.context, demo=True, data=Path(directory)):
            seed = Path(directory) / "dashboard.yaml"
            seed.write_text("""targets:
  production:
    connection: docker_socket
    socket: /tmp/production.sock
    swarm: true
    pages: [stacks]
  staging:
    connection: docker_socket
    socket: /tmp/staging.sock
    swarm: true
    pages: [stacks]
""")
            dashboard = server.load_dashboard(seed)
            for target in ("production", "staging"):
                self.assertEqual(dashboard.targets[target][1]["_storage"], target)
            self.assertEqual(dashboard.run("staging", "stacks.inspect", {"name": "frontend"})["saved"], False)
            self.assertFalse((Path(directory) / "targets").exists())
            for target in ("production", "staging"):
                dashboard.run(target, "stacks.save", {"name": "frontend", "type": "git",
                              "git_url": "https://github.com/example/platform.git", "ref": target})
            for target in ("production", "staging"):
                source = dashboard.run(target, "stacks.inspect", {"name": "frontend"})
                self.assertEqual(source["ref"], target)
                self.assertFalse(source["hasToken"])
                self.assertNotIn("token", source)
            self.assertTrue((Path(directory) / "state.sqlite").is_file())
            self.assertFalse((Path(directory) / "targets" / "staging" / "declarack.sqlite").exists())
