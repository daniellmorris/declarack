"""Manager-scheduled node jobs and on-demand node-local collectors."""

import json
import logging
import re
import threading
import time
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from backend.adapters.docker import node_agent
from backend.adapters.docker.validation import (
    AGENT_LABEL,
    AGENT_TTL,
    RESOURCE_ID,
    valid_name,
)
from backend.adapters_support import decode_output
from backend.api_support import ApiError
from backend.compatibility import LEGACY_WORKER_LABEL, worker_expiry
from backend.errors import OperationError
from backend.host_metrics import METRIC_MOUNTS, now
from backend.ssh_transport import docker_socket


class NodeJobs:
    def __init__(self, context, client):
        self.context, self.client = context, client
        self.slots = threading.BoundedSemaphore(3)
        self.demo_volume_lock = threading.Lock()
        self.demo_volumes = {
            "n1": {"gateway-cache": ["gateway.1"]},
            "n2": {"postgres-data": ["postgres.1"], "app-cache": []},
            "n3": {"postgres-data": [], "uploads": ["web.2"]},
            "n4": {"redis-data": ["redis.1"]},
        }

    def demo_node_operation(self, node_id, operation, name):
        if node_id not in self.demo_volumes:
            raise ApiError("Unknown demo node.", 404)
        if operation == "metrics":
            sample = int(node_id[1:])
            gib = 1024**3
            return {
                "sampledAt": now(),
                "cpu": 14.5 + sample * 3.4,
                "load": [0.42, 0.68, 0.71],
                "memory": {
                    "MemTotal": 16 * gib,
                    "MemAvailable": (12 - sample) * gib,
                    "SwapTotal": 2 * gib,
                    "SwapFree": 2 * gib,
                },
                "disk": {
                    "path": "/etc",
                    "total": 120 * gib,
                    "available": (98 - sample * 8) * gib,
                },
                "network": [
                    {"name": "eth0", "rx": 81240 * sample, "tx": 45360 * sample}
                ],
                "uptime": 862540,
                "kernel": "6.8.0-52-generic",
            }
        if operation == "volume-inspect":
            if name not in self.demo_volumes[node_id]:
                raise ApiError("Volume not found.", 404)
            return {
                "Name": name,
                "Driver": "local",
                "Scope": "local",
                "Labels": {},
                "Options": {},
            }
        with self.demo_volume_lock:
            entries = self.demo_volumes[node_id]
            if operation in ("volumes", "volume-sizes"):
                return {
                    "items": [
                        {
                            "name": key,
                            "driver": "local",
                            "scope": "local",
                            "containers": attached,
                            "size_bytes": 125000000
                            if operation == "volume-sizes"
                            else None,
                            "size_status": "available"
                            if operation == "volume-sizes"
                            else "not_collected",
                            "sampled_at": now()
                            if operation == "volume-sizes"
                            else None,
                        }
                        for key, attached in sorted(entries.items())
                    ],
                    "warnings": [],
                }
            if operation == "volume-create":
                entries.setdefault(name, [])
            else:
                if name not in entries:
                    raise ApiError("Volume not found.", 404)
                if entries[name]:
                    raise ApiError("Docker reports this volume is in use.", 409)
                del entries[name]
        return {"ok": True}

    def worker_spec(
        self,
        node_id,
        job_name,
        operation,
        volume_name,
        *,
        target=None,
        binding=None,
        command=None,
    ):
        target = target or {}
        profile = (
            binding["mount_profile"]
            if binding
            else ("host_metrics" if operation == "metrics" else "docker_socket")
        )
        disk_path = target.get("metrics_disk_path", self.context.metrics_disk_path)
        host_metrics = profile == "host_metrics"
        sources = dict(METRIC_MOUNTS) if host_metrics else {}
        if profile == "docker_socket":
            sources[target.get("worker_socket", self.context.worker_socket)] = (
                "/var/run/docker.sock"
            )
        if host_metrics and not Path(disk_path).is_absolute():
            raise ApiError(
                "Set DECLARACK_HOST_DISK_PATH to an absolute node path.", 409
            )
        if host_metrics:
            sources[disk_path] = "/host-disk"
        env = ["PYTHONDONTWRITEBYTECODE=1"]
        if host_metrics:
            env.append("DECLARACK_HOST_DISK_PATH=" + disk_path)
        mounts = [
            {
                "Type": "bind",
                "Source": source,
                "Target": target,
                "ReadOnly": host_metrics,
                **(
                    {"BindOptions": {"NonRecursive": True}}
                    if target == "/host-disk"
                    else {}
                ),
            }
            for source, target in sources.items()
        ]
        if profile == "volume_readonly":
            name = binding.get("volume_name")
            if not isinstance(name, str) or not re.fullmatch(
                r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name
            ):
                raise ApiError("Invalid volume name.")
            mounts.append(
                {
                    "Type": "volume",
                    "Source": name,
                    "Target": "/volume",
                    "ReadOnly": True,
                    "VolumeOptions": {"NoCopy": True},
                }
            )
        args = command or [
            "python",
            "-m",
            "backend.adapters.docker.node_agent",
            operation,
        ]
        if volume_name:
            args.append(volume_name)
        return {
            "Name": job_name,
            "Labels": {AGENT_LABEL: "1", AGENT_TTL: str(int(time.time()) + 180)},
            "TaskTemplate": {
                "ContainerSpec": {
                    "Image": target.get("agent_image", self.context.agent_image),
                    "Labels": {AGENT_LABEL: "1"},
                    "Command": args,
                    "Mounts": mounts,
                    "ReadOnly": True,
                    "Env": env,
                },
                "Placement": {"Constraints": ["node.id==" + node_id]},
                "RestartPolicy": {"Condition": "none"},
                "LogDriver": {
                    "Name": "json-file",
                    "Options": {"max-size": "1m", "max-file": "1"},
                },
            },
            "Mode": {"ReplicatedJob": {"MaxConcurrent": 1, "TotalCompletions": 1}},
        }

    def await_worker(self, job_id, call=None, output="agent_json", timeout=45):
        call = call or self.client.request
        deadline = time.monotonic() + timeout
        query = quote(json.dumps({"service": [job_id]}), safe="")
        while time.monotonic() < deadline:
            tasks = call("/tasks?filters=" + query)
            for task in tasks:
                status = task["Status"]
                if status["State"] == "complete":
                    # The log broker can take a moment to make a completed task's output visible.
                    try:
                        raw = call(
                            f"/tasks/{task['ID']}/logs?stdout=true&stderr=false",
                            binary=True,
                        )
                    except ApiError:
                        continue
                    if output != "agent_json":
                        return decode_output(
                            self.client.log_text(raw).encode(), output
                        )
                    if result_line := next(
                        (
                            line
                            for line in self.client.log_text(raw).splitlines()
                            if line.startswith(node_agent.PREFIX)
                        ),
                        None,
                    ):
                        try:
                            data = json.loads(result_line[len(node_agent.PREFIX) :])
                            if "error" in data:
                                raise ApiError(data["error"], data.get("status", 502))
                            return data["result"]
                        except (ValueError, KeyError, TypeError) as exc:
                            raise ApiError(
                                "Worker job returned invalid output.", 502
                            ) from exc
                elif status["State"] in (
                    "failed",
                    "rejected",
                    "orphaned",
                    "shutdown",
                    "remove",
                ):
                    message = (
                        status.get("Err") or status.get("Message") or "Unknown error"
                    )
                    raise ApiError("Worker job failed: " + message, 502)
            time.sleep(1)
        raise ApiError("Worker job timed out or returned no output.", 504)

    def worker_operation(
        self,
        node_id,
        operation,
        name,
        *,
        call=None,
        target=None,
        binding=None,
        command=None,
    ):
        call = call or self.client.request
        target = target or {}
        if not target.get("agent_image", self.context.agent_image):
            raise ApiError(
                "Set the published Declarack image to enable node jobs.", 409
            )
        metrics_job = (
            binding["mount_profile"] == "host_metrics"
            if binding
            else operation == "metrics"
        )
        if metrics_job and not target.get("host_metrics", self.context.host_metrics):
            raise ApiError(
                "Enable host metrics on this target to collect snapshots.", 409
            )
        node = call("/nodes/" + node_id)
        if (
            node["Spec"]["Availability"] != "active"
            or node["Status"]["State"] != "ready"
        ):
            raise ApiError(
                "This node must be ready and active to run a worker job.", 409
            )
        # Inventory refreshes may overlap with an action. Wait for admission
        # before submitting a job; a submitted write is never retried here.
        if not self.slots.acquire(timeout=10):
            raise ApiError("All node job slots are busy. Try again shortly.", 429)
        job_name = "declarack-node-" + uuid4().hex
        try:
            spec = self.worker_spec(
                node_id,
                job_name,
                operation,
                name,
                target=target,
                binding=binding,
                command=command,
            )
            job_id = call("/services/create", "POST", spec)["ID"]
            return self.await_worker(
                job_id, call, binding.get("output", "json") if binding else "agent_json",
                timeout=binding.get("timeout", 45) if binding else 45,
            )
        except (ApiError, OperationError) as error:
            write = (
                binding.get("write", False)
                if binding
                else operation in ("volume-create", "volume-remove")
            )
            if write and error.status >= 500:
                raise ApiError(
                    str(error)
                    + " The outcome may be unknown. Refresh the node before retrying.",
                    error.status,
                ) from error
            raise
        finally:
            try:
                call("/services/" + job_name, "DELETE")
            except ApiError as error:
                if error.status != 404:
                    logging.getLogger(__name__).warning(
                        "Could not remove node job %s: %s", job_name, error.message
                    )
            finally:
                self.slots.release()

    def configured_worker(self, call, target, node_id, binding, command):
        try:
            return self.worker_operation(
                node_id,
                None,
                None,
                call=call,
                target=target,
                binding=binding,
                command=command,
            )
        except ApiError as error:
            raise OperationError(error.message, error.status) from error

    def cleanup_workers(self, target, stop):
        queries = [
            quote(json.dumps({"label": [label + "=1"]}), safe="")
            for label in (AGENT_LABEL, LEGACY_WORKER_LABEL)
        ]
        while not stop.is_set():
            try:
                socket_path = docker_socket(target)
                if stop.is_set():
                    return
                for query in queries:
                    for service in self.client.request(
                        "/services?filters=" + query, socket_path=socket_path
                    ):
                        expiry = worker_expiry(service["Spec"].get("Labels", {}))
                        if expiry.isdecimal() and int(expiry) < time.time():
                            self.client.request(
                                "/services/" + service["ID"],
                                "DELETE",
                                socket_path=socket_path,
                            )
                    for network in self.client.request(
                        "/networks?filters=" + query, socket_path=socket_path
                    ):
                        expiry = worker_expiry(network.get("Labels", {}))
                        if expiry.isdecimal() and int(expiry) < time.time():
                            try:
                                self.client.request(
                                    "/networks/" + network["Id"],
                                    "DELETE",
                                    socket_path=socket_path,
                                )
                            except ApiError:
                                pass
            except (ApiError, OperationError):
                pass
            stop.wait(60)

    def node_job(self, node_id, operation, body=None):
        if operation not in node_agent.VOLUME_OPS | {"metrics"}:
            raise ApiError("Unknown node job operation.", 404)
        if not self.context.demo and not RESOURCE_ID.fullmatch(node_id):
            raise ApiError("Invalid node ID.")
        name = (
            valid_name((body or {}).get("name"))
            if operation in ("volume-create", "volume-remove")
            else None
        )
        self.client.manager()
        if self.context.demo:
            return self.demo_node_operation(node_id, operation, name)
        return self.worker_operation(node_id, operation, name)
