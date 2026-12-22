"""Linux host metrics collector shared by Swarm jobs and SSH targets.

Keep this module self-contained. The SSH adapter sends its source to a host
that has Python but does not need Declarack installed.
"""

import os
import time
from datetime import datetime, timezone
from pathlib import Path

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
    paths = {
        target: source if local else target for source, target in METRIC_MOUNTS.items()
    }
    disk_path = "/" if local else os.environ["DECLARACK_HOST_DISK_PATH"]
    before, interfaces_before, started = (
        cpu(paths["/host-stat"]),
        network(paths["/host-net"]),
        time.monotonic(),
    )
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
    return {
        "sampledAt": now(),
        "cpu": round(max(0, min(100, (total - idle) * 100 / total)), 1)
        if total > 0
        else None,
        "load": list(map(float, Path(paths["/host-loadavg"]).read_text().split()[:3])),
        "memory": memory,
        "disk": {
            "path": disk_path,
            "total": disk.f_blocks * disk.f_frsize,
            "available": disk.f_bavail * disk.f_frsize,
        },
        "network": [
            {
                "name": name,
                "rx": round(max(0, counts[0] - interfaces_before[name][0]) / elapsed),
                "tx": round(max(0, counts[1] - interfaces_before[name][1]) / elapsed),
            }
            for name, counts in sorted(interfaces_after.items())
            if name in interfaces_before
        ],
        "uptime": float(Path(paths["/host-uptime"]).read_text().split()[0]),
        "kernel": Path(paths["/host-kernel"]).read_text().strip(),
    }
