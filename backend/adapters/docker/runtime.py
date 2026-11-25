"""Compose the built-in Docker/Swarm integration services for the HTTP host."""

from backend.adapters.docker import node_agent
from backend.adapters.docker.client import DockerClient
from backend.adapters.docker.context import DockerContext
from backend.adapters.docker.legacy_routes import legacy_routes
from backend.adapters.docker.lifecycle import IntegrationLifecycle
from backend.adapters.docker.resources import DockerResources
from backend.adapters.swarm.jobs import NodeJobs
from backend.adapters.swarm.stacks import StackService
from backend.adapters.swarm.workflows import SwarmWorkflows
from backend.api_support import ApiError
from backend.demo_data import demo_docker
from backend.errors import ConfigError
from backend.storage import get_storage

context = DockerContext()
client = DockerClient(context)
jobs = NodeJobs(context, client)
resources = DockerResources(context, client)
stacks = StackService(context, client, jobs, storage=lambda: get_storage(context.data))
workflows = SwarmWorkflows(context, client, resources, stacks)
lifecycle = IntegrationLifecycle(context, jobs)
app = legacy_routes(resources, stacks, jobs)


def default_configuration():
    try:
        swarm = context.demo or bool(
            client.request("/info").get("Swarm", {}).get("ControlAvailable")
        )
    except ApiError:
        swarm = True
    features = (
        [
            "overview",
            "services",
            "nodes",
            "stacks",
            "tasks",
            "configs",
            "secrets",
            "volumes",
            "host_metrics",
            "networks",
            "containers",
        ]
        if swarm
        else ["compose", "containers", "networks", "volumes", "images", "disk_usage"]
    )
    config = {
        "targets": {
            "local": {
                "connection": "docker_socket",
                "socket": context.socket,
                "swarm": swarm,
                "features": features,
                "label": "Production Swarm" if context.demo else "Local Docker",
                "agent_image": context.agent_image,
                "host_metrics": context.host_metrics,
            }
        }
    }
    if swarm:
        config["legacy_workspace"] = "local"
    return config


def prepare_configuration(config):
    legacy = config.get("legacy_workspace")
    if legacy is not None:
        if not isinstance(legacy, str):
            raise ConfigError("legacy_workspace must name a configured Swarm target.")
        target = config.get("targets", {}).get(legacy, {})
        if target.get("connection") != "docker_socket" or not target.get("swarm"):
            raise ConfigError("legacy_workspace must name a configured Swarm target.")
    return config


def execution_services(operation_runs):
    services = {
        "demo_mode": context.demo,
        "agent_image": context.agent_image,
        "docker_request": client.request,
        "agent_run": node_agent.run,
        "swarm_exec": jobs.configured_worker,
        "operation_runs": operation_runs,
        "storage": lambda: get_storage(context.data),
        "docker_log_text": client.log_text,
    }
    if context.demo:

        def demo_worker(call, target, node_id, binding, command):
            operation, *args = command[3:]
            if operation in ("containers", "networks", "container-inspect", "network-inspect"):
                if operation in ("containers", "networks"):
                    path = "/containers/json?all=true" if operation == "containers" else "/networks"
                    return {"items": demo_docker(path)}
                path = "/containers/" + args[0] + "/json" if operation == "container-inspect" else "/networks/" + args[0]
                return demo_docker(path)
            return jobs.demo_node_operation(
                f"n{int(node_id)}", operation, args[0] if args else None
            )

        services.update(docker_request=demo_docker, swarm_exec=demo_worker)
    return services
