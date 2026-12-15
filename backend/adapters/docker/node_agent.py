"""One-shot operations executed on a selected Swarm node."""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from backend.api_support import ApiError

PREFIX = "declarack-result:"
VOLUME_OPS = {"volume-inspect", "volume-sizes", "volumes", "volume-create", "volume-remove"}
METRIC_MOUNTS = {
    "/proc/stat": "/host-stat",
    "/proc/meminfo": "/host-meminfo",
    "/proc/loadavg": "/host-loadavg",
    "/proc/uptime": "/host-uptime",
    "/proc/1/net/dev": "/host-net",
    "/proc/sys/kernel/osrelease": "/host-kernel",
}


def now():
    return datetime.now(timezone.utc).isoformat()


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

def cpu(path):
    values = list(map(int, Path(path).read_text().splitlines()[0].split()[1:9]))
    return sum(values), values[3] + values[4]


def network(path):
    result = {}
    for line in Path(path).read_text().splitlines()[2:]:
        name, counters = line.split(":", 1)
        fields = counters.split()
        result[name.strip()] = (int(fields[0]), int(fields[8]))
    return result


def metrics(local=False):
    paths = {target: source if local else target for source, target in METRIC_MOUNTS.items()}
    disk_path = "/" if local else os.environ["DECLARACK_HOST_DISK_PATH"]
    before, interfaces_before, started = cpu(paths["/host-stat"]), network(paths["/host-net"]), time.monotonic()
    time.sleep(1)
    after, interfaces_after = cpu(paths["/host-stat"]), network(paths["/host-net"])
    elapsed = time.monotonic() - started
    total = after[0] - before[0]
    idle = after[1] - before[1]
    memory = {}
    for line in Path(paths["/host-meminfo"]).read_text().splitlines():
        key, value = line.split(":", 1)
        if key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
            memory[key] = int(value.split()[0]) * 1024
    disk = os.statvfs(disk_path if local else "/host-disk")
    return {"sampledAt": now(), "cpu": round(max(0, min(100, (total - idle) * 100 / total)), 1) if total > 0 else None,
            "load": list(map(float, Path(paths["/host-loadavg"]).read_text().split()[:3])),
            "memory": memory, "disk": {"path": disk_path, "total": disk.f_blocks * disk.f_frsize, "available": disk.f_bavail * disk.f_frsize},
            "network": [{"name": name, "rx": round(max(0, counts[0] - interfaces_before[name][0]) / elapsed),
                         "tx": round(max(0, counts[1] - interfaces_before[name][1]) / elapsed)}
                        for name, counts in sorted(interfaces_after.items()) if name in interfaces_before],
            "uptime": float(Path(paths["/host-uptime"]).read_text().split()[0]), "kernel": Path(paths["/host-kernel"]).read_text().strip()}


def run(operation, name, docker):
    if operation in ("containers", "networks"):
        from backend.compatibility import is_worker
        path = "/containers/json?all=true" if operation == "containers" else "/networks"
        items = [item for item in docker(path) if not is_worker(item.get("Labels") or {})]
        if operation == "containers":
            items = [{**item, "task_id": (item.get("Labels") or {}).get("com.docker.swarm.task.id")} for item in items]
        return {"items": items}
    if operation in ("container-inspect", "network-inspect"):
        return docker(("/containers/" if operation == "container-inspect" else "/networks/") + quote(name, safe="") + ("/json" if operation == "container-inspect" else ""))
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
    docker = DockerClient(DockerContext()).request

    try:
        operation, *args = sys.argv[1:]
        if operation in ("stack-volumes", "stack-volumes-remove") and len(args) == 1:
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
    except (OSError, ValueError, KeyError, IndexError) as error:
        payload = json.dumps({"error": str(error), "status": 502})
    print(PREFIX + payload, flush=True)


if __name__ == "__main__":
    main()
