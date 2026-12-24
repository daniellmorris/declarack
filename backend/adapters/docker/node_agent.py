"""One-shot operations executed on a selected Swarm node."""

import json
import re
import subprocess
import sys
import time
from urllib.parse import quote, urlencode

from backend.adapters.docker.identifiers import DOCKER_ID, VOLUME_NAME
from backend.api_support import ApiError
from backend.compatibility import is_worker
from backend.host_metrics import metrics, now

PREFIX = "declarack-result:"
VOLUME_OPS = {"volume-inspect", "volume-sizes", "volumes", "volume-create", "volume-remove"}


def volumes(docker, with_sizes=False):
    response = docker("/volumes")
    sizes = {}
    sampled = None
    if with_sizes:
        usage = docker("/system/df?type=volume")
        sizes = {item["Name"]: (item.get("UsageData") or {}).get("Size")
                 for item in usage.get("Volumes") or []}
        sampled = now()
    attached = {}
    for container in docker("/containers/json?all=true"):
        for mount in container.get("Mounts") or []:
            if mount.get("Type") == "volume":
                names = container.get("Names") or [container["Id"][:12]]
                attached.setdefault(mount["Name"], []).append(names[0].lstrip("/"))
    def size_fields(name):
        size = sizes.get(name)
        available = type(size) is int and size >= 0
        return {"size_bytes": size if available else None,
                "size_status": "not_collected" if not with_sizes else "available" if available else "unavailable",
                "sampled_at": sampled}

    return {"items": [{"name": item["Name"], "driver": item["Driver"], "scope": item["Scope"],
                       "containers": sorted(set(attached.get(item["Name"], []))), **size_fields(item["Name"])}
                      for item in response.get("Volumes") or []],
            "warnings": response.get("Warnings") or []}


def owned_volume(volume, stack):
    return (volume.get("Scope") == "local" and volume.get("Driver") == "local"
            and not volume.get("Options") and bool(volume.get("CreatedAt"))
            and (volume.get("Labels") or {}).get("com.docker.stack.namespace") == stack)


def stack_volumes(docker, payload, remove=False):
    stack = payload["stack"]
    if remove:
        for item in payload["items"]:
            path = "/volumes/" + quote(item["name"], safe="")
            deadline = time.monotonic() + 15
            while True:
                volume = docker(path)
                if not owned_volume(volume, stack) or volume["CreatedAt"] != item["created"]:
                    raise ValueError("A selected volume changed after review: " + item["name"])
                try:
                    docker(path, "DELETE")
                    break
                except ApiError as error:
                    if error.status != 409:
                        raise
                    # Stack removal may finish before the worker releases its
                    # task's mount. Never force removal or skip identity checks.
                    if time.monotonic() >= deadline:
                        raise ApiError(f"Volume {item['name']} is still attached to a container.", 409) from error
                    time.sleep(.5)
        return {"ok": True}

    names = set(payload["names"])
    service_ids = set(payload["service_ids"])
    foreign = {mount["Name"] for container in docker("/containers/json?all=true")
               if (container.get("Labels") or {}).get("com.docker.swarm.service.id") not in service_ids
               for mount in container.get("Mounts") or [] if mount.get("Type") == "volume"}
    response = docker("/volumes")
    return {"items": [{"name": volume["Name"], "created": volume["CreatedAt"]}
                      for volume in response.get("Volumes") or []
                      if volume["Name"] in names - foreign and owned_volume(volume, stack)],
            "warnings": response.get("Warnings") or []}

CONTAINER_WRITES = {
    "start": {},
    "stop": {"t": 10},
    "restart": {"t": 10},
    "pause": {},
    "unpause": {},
    "rename": {},
    "remove": {"force": "false", "v": "false"},
}
NETWORK_WRITES = {"remove", "connect", "disconnect"}


def create_node_resource(client, resource, name, args):
    if not VOLUME_NAME.fullmatch(name):
        raise ValueError("Invalid resource name.")
    if resource == "containers" and len(args) == 2:
        image, options = args
        config = json.loads(options)
        return client.request("/containers/create?" + urlencode({"name": name}), "POST", {**config, "Image": image})
    if resource == "networks" and len(args) == 2:
        driver, options = args
        if driver not in ("bridge", "macvlan", "ipvlan"):
            raise ValueError("Choose bridge, macvlan, or ipvlan for a node-local network.")
        config = json.loads(options)
        if config.get("Scope", "local") != "local":
            raise ValueError("Choose local scope for a node network.")
        return client.request("/networks/create", "POST", {**config, "Name": name, "Driver": driver, "Scope": "local"})
    raise ValueError("Invalid node creation arguments.")


def node_resource(client, resource, action, args):
    identifier, *extra = args
    if action == "create":
        return create_node_resource(client, resource, identifier, extra)
    if not DOCKER_ID.fullmatch(identifier):
        raise ValueError("Invalid Docker resource ID.")
    path = f"/{resource}/{identifier}"
    if resource == "containers":
        if action == "stats" and not extra:
            stats = client.request(path + "/stats?stream=false&one-shot=true")
            fields = ("read", "cpu_stats", "precpu_stats", "memory_stats", "networks", "pids_stats")
            return {key: stats[key] for key in fields if key in stats}
        if action == "logs" and not extra:
            raw = client.request(path + "/logs?stdout=true&stderr=true&timestamps=true&tail=100", binary=True)
            return {"logs": client.log_text(raw).encode()[-32000:].decode(errors="replace")}
        if action not in CONTAINER_WRITES:
            raise ValueError("Unknown node container operation.")
        details = client.request(path + "/json")
        if is_worker(details.get("Config", {}).get("Labels")):
            raise ApiError("Declarack helper containers cannot be modified.", 409)
        query = CONTAINER_WRITES[action]
        if action == "rename":
            if len(extra) != 1 or not VOLUME_NAME.fullmatch(extra[0]):
                raise ValueError("Invalid container name.")
            query = {"name": extra[0]}
        elif extra:
            raise ValueError("Unexpected container arguments.")
        method = "DELETE" if action == "remove" else "POST"
        if method == "POST":
            path += "/" + action
        client.request(path + ("?" + urlencode(query) if query else ""), method)
    elif resource == "networks" and action in NETWORK_WRITES:
        network = client.request(path)
        if network.get("Scope") != "local" or is_worker(network.get("Labels")):
            raise ApiError("Choose a node-local network. Manage Swarm networks through the manager.", 409)
        if action == "remove" and not extra:
            client.request(path, "DELETE")
        elif action != "remove" and len(extra) == (2 if action == "connect" else 1) and DOCKER_ID.fullmatch(extra[0]):
            container = client.request(f"/containers/{extra[0]}/json")
            if is_worker(container.get("Config", {}).get("Labels")):
                raise ApiError("Declarack helper containers cannot be modified.", 409)
            body = {"Container": extra[0]}
            if action == "connect":
                body["EndpointConfig"] = json.loads(extra[1])
            client.request(path + "/" + action, "POST", body)
        else:
            raise ValueError("Invalid network operation arguments.")
    else:
        raise ValueError("Unknown node resource operation.")
    return {"ok": True}


def run(operation, name, docker):
    if operation in ("containers", "networks"):
        path = "/containers/json?all=true" if operation == "containers" else "/networks"
        items = [item for item in docker(path) if not is_worker(item.get("Labels") or {})]
        if operation == "containers":
            items = [{**item, "task_id": (item.get("Labels") or {}).get("com.docker.swarm.task.id")} for item in items]
        return {"items": items}
    if operation in ("container-inspect", "network-inspect"):
        return docker(("/containers/" if operation == "container-inspect" else "/networks/") + quote(name, safe="") + ("/json" if operation == "container-inspect" else ""))
    if operation == "images":
        fields = ("Id", "RepoTags", "RepoDigests", "Size", "Created")
        return {"items": [
            {key: image[key] for key in fields if key in image}
            for image in docker("/images/json")
        ]}
    if operation == "metrics":
        return metrics()
    if operation in ("volumes", "volume-sizes"):
        return volumes(docker, with_sizes=operation == "volume-sizes")
    if operation == "volume-inspect":
        return docker("/volumes/" + quote(name, safe=""))
    if operation == "volume-create":
        docker("/volumes/create", "POST", {"Name": name, "Driver": "local"})
        return {"ok": True}
    if operation == "volume-remove":
        docker("/volumes/" + quote(name, safe=""), "DELETE")
        return {"ok": True}
    raise ValueError("Unknown agent operation.")


def main():
    from backend.adapters.docker.client import DockerClient
    from backend.adapters.docker.context import DockerContext
    from backend.adapters.docker.validation import valid_name
    client = DockerClient(DockerContext())
    docker = client.request

    try:
        operation, *args = sys.argv[1:]
        if operation == "node-resource" and len(args) >= 3:
            result = node_resource(client, args[0], args[1], args[2:])
        elif operation == "image-pull" and len(args) == 1:
            reference = args[0]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,254}", reference):
                raise ValueError("Enter a valid image tag or digest.")
            completed = subprocess.run(
                ["docker", "image", "pull", reference],
                capture_output=True, text=True, timeout=100, check=False,
            )
            if completed.returncode:
                raise ApiError("Node image pull failed: " + completed.stderr.strip()[-1000:], 502)
            result = {"reference": reference, "pulled": True}
        elif operation in ("stack-volumes", "stack-volumes-remove") and len(args) == 1:
            result = stack_volumes(docker, json.loads(args[0]), remove=operation.endswith("-remove"))
        else:
            name = valid_name(args[0]) if operation in ("volume-create", "volume-remove", "volume-inspect", "container-inspect", "network-inspect") and args else None
            if len(args) != (1 if operation in ("volume-create", "volume-remove", "volume-inspect", "container-inspect", "network-inspect") else 0):
                raise ValueError("Invalid agent arguments.")
            result = run(operation, name, docker)
        payload = json.dumps({"result": result}, separators=(",", ":"))
        if len(payload.encode()) > 256 * 1024:
            raise ValueError("Agent result exceeds 256 KiB.")
    except ApiError as error:
        payload = json.dumps({"error": error.message, "status": error.status})
    except (OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired) as error:
        payload = json.dumps({"error": str(error), "status": 502})
    print(PREFIX + payload, flush=True)


if __name__ == "__main__":
    main()
