import unittest
from unittest.mock import Mock, call

from backend.adapters.docker.node_agent import node_resource
from backend.api_support import ApiError


class NodeResourceActions(unittest.TestCase):
    identifier = "a" * 64

    def test_remove_uses_local_container_and_retains_volumes(self):
        client = Mock()
        client.request.return_value = {"Config": {}}
        self.assertEqual(
            node_resource(client, "containers", "remove", [self.identifier]),
            {"ok": True},
        )
        path = f"/containers/{self.identifier}"
        self.assertEqual(client.request.call_args_list, [
            call(path + "/json"),
            call(path + "?force=false&v=false", "DELETE"),
        ])

    def test_mutations_reject_helper_containers_and_overlay_networks(self):
        client = Mock()
        client.request.return_value = {"Config": {"Labels": {"io.declarack.worker-job": "1"}}}
        with self.assertRaisesRegex(ApiError, "helper containers"):
            node_resource(client, "containers", "stop", [self.identifier])
        client.request.assert_called_once()
        client.reset_mock()
        client.request.return_value = {"Scope": "swarm"}
        with self.assertRaisesRegex(ApiError, "through the manager"):
            node_resource(client, "networks", "remove", [self.identifier])
        client.request.assert_called_once()

    def test_creation_applies_typed_options_on_the_selected_engine(self):
        client = Mock()
        node_resource(client, "containers", "create", [
            "fixture", "example:local", '{"Env":["QA=1"],"Image":"ignored"}',
        ])
        client.request.assert_called_once_with(
            "/containers/create?name=fixture", "POST", {"Env": ["QA=1"], "Image": "example:local"},
        )
        client.reset_mock()
        node_resource(client, "networks", "create", [
            "fixture", "bridge", '{"Internal":true,"Labels":{"qa":"fixture"}}',
        ])
        client.request.assert_called_once_with(
            "/networks/create", "POST",
            {"Name": "fixture", "Driver": "bridge", "Scope": "local",
             "Internal": True, "Labels": {"qa": "fixture"}},
        )
        client.reset_mock()
        with self.assertRaisesRegex(ValueError, "node-local network"):
            node_resource(client, "networks", "create", ["fixture", "overlay", "{}"])
        client.request.assert_not_called()
