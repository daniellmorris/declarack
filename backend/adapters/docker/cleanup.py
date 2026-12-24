"""Inventory and revalidate explicitly selected standalone cleanup candidates."""

import re
from urllib.parse import quote

from backend.adapters.docker.identifiers import constrained
from backend.api_support import ApiError
from backend.compatibility import is_worker
from backend.errors import ConfigError, OperationError
from backend.ssh_transport import docker_socket

CLEANUP_ID = re.compile(r"(sha256:)?[a-f0-9]{64}")
STOPPED = {"created", "exited", "dead"}


def stopped_container(container):
    labels = container.get("Labels") or {}
    return (
        container.get("State") in STOPPED
        and not is_worker(labels)
        and "com.docker.compose.project" not in labels
        and "com.docker.swarm.service.id" not in labels
    )


def dangling_images(call):
    return call('/images/json?filters=%7B%22dangling%22%3A%5B%22true%22%5D%7D')


def candidates(call):
    containers = call("/containers/json?all=true")
    referenced = {container.get("ImageID") for container in containers}
    try:
        usage = call("/system/df")
    except ApiError:
        # Docker can fail to size an unrelated layer while a container is being removed.
        usage = {}
    container_sizes = {item["Id"]: item.get("SizeRw") for item in usage.get("Containers") or []}
    image_sizes = {item["Id"]: item.get("UniqueSize") for item in usage.get("Images") or []}
    return [
        {
            "id": item["Id"],
            "kind": "container",
            "name": (item.get("Names") or [item["Id"]])[0].lstrip("/"),
            "bytes": container_sizes.get(item["Id"]),
        }
        for item in containers
        if stopped_container(item)
    ] + [
        {"id": item["Id"], "kind": "image", "name": item["Id"], "bytes": image_sizes.get(item["Id"])}
        for item in dangling_images(call)
        if item["Id"] not in referenced
    ]


def remove(call, kind, identifier):
    encoded = quote(identifier, safe="")
    if kind == "container":
        container = call(f"/containers/{encoded}/json")
        if not stopped_container({
            "State": container.get("State", {}).get("Status"),
            "Labels": container.get("Config", {}).get("Labels"),
        }):
            raise OperationError("This container is no longer eligible for cleanup. Refresh the list.", 409)
        call(f"/containers/{encoded}?force=false&v=false", "DELETE")
    elif kind == "image":
        if not any(item["Id"] == identifier for item in dangling_images(call)):
            raise OperationError("This image is no longer dangling. Refresh the list.", 409)
        call(f"/images/{encoded}?force=false&noprune=true", "DELETE")
    return {"removed": identifier}


def register(registry, services):
    def validate(binding, schema):
        if binding.get("action") not in ("list", "remove"):
            raise ConfigError("Unknown Docker cleanup action.")
        if binding["action"] == "remove" and not constrained(schema.get("id", {}), CLEANUP_ID):
            raise ConfigError("Docker cleanup removal requires a constrained resource ID.")

    def execute(target, binding, inputs):
        def call(path, method="GET"):
            return services["docker_request"](path, method, socket_path=docker_socket(target))

        if binding["action"] == "list":
            return candidates(call)
        if inputs["kind"] not in ("container", "image"):
            raise OperationError("Choose a container or image to remove.")
        return remove(call, inputs["kind"], inputs["id"])

    registry.executor("docker.cleanup", "docker_socket", validate, execute)
