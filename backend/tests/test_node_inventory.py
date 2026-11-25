"""Node-local inventory routing, identity annotation and partial failure contracts."""
import unittest
from pathlib import Path

from backend.adapter_registry import discover
from backend.adapters.docker.node_agent import run
from backend.dashboard_core import Dashboard
from backend.errors import OperationError

ROOT = Path(__file__).resolve().parents[2]


class NodeInventory(unittest.TestCase):
    def test_agent_excludes_helpers_and_preserves_task_identity(self):
        rows = [{"Id": "a" * 64, "Labels": {"com.docker.swarm.task.id": "task"}},
                {"Id": "b" * 64, "Labels": {"io.declarack.worker-job": "1"}}]
        result = run("containers", None, lambda path: rows)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["task_id"], "task")
        calls = []
        run("network-inspect", "a" * 64, lambda path: calls.append(path))
        self.assertEqual(calls, ["/networks/" + "a" * 64])

    def test_fanout_marks_manager_engine_and_keeps_worker_failures_visible(self):
        manager, worker = "a" * 25, "b" * 25
        nodes = [{"ID": manager, "Description": {"Hostname": "manager"}},
                 {"ID": worker, "Description": {"Hostname": "worker"}}]
        def call(path, *args, **kwargs):
            if path == "/info": return {"Swarm": {"ControlAvailable": True, "NodeID": manager}}
            if path == "/nodes": return nodes
            return next(n for n in nodes if path == "/nodes/" + n["ID"])
        def execute(call, target, node, binding, command):
            if node == worker: raise OperationError("Worker unavailable", 503)
            return {"items": [{"Id": "c" * 64}]}
        registry = discover([ROOT / "backend/adapters"], {"docker_request": call, "swarm_exec": execute})
        dashboard = Dashboard({"targets": {"test": {"connection": "docker_socket", "socket": "/tmp/unused.sock", "swarm": True, "features": ["containers", "networks"]}}}, registry)
        for operation in ("containers.list", "networks.list"):
            result = dashboard.run("test", operation, {"node_id": "all"})
            self.assertTrue(result["nodes"][0]["result"]["items"][0]["manager_engine"])
            self.assertEqual(result["nodes"][1]["error"], "Worker unavailable")
        with self.assertRaises(OperationError):
            dashboard.run("test", "containers.node.raw", {"id": "c" * 64, "node_id": worker})

    def test_inventory_jobs_label_their_containers_for_exclusion(self):
        from types import SimpleNamespace

        from backend.adapters.swarm.jobs import NodeJobs

        context = SimpleNamespace(agent_image="declarack:test", worker_socket="/var/run/docker.sock", metrics_disk_path="/")
        jobs = NodeJobs(context, None)
        spec = jobs.worker_spec("a" * 25, "fixture", "containers", None,
                                binding={"mount_profile": "docker_socket"}, command=["python", "fixture"])
        self.assertEqual(spec["TaskTemplate"]["ContainerSpec"]["Labels"]["io.declarack.worker-job"], "1")
