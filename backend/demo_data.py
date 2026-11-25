"""Sample Docker responses used by the configured demo target."""

from copy import deepcopy
from urllib.parse import urlsplit

from backend.errors import OperationError


def identifier(number):
    return str(number).zfill(25)


NODES = [
    {"ID": identifier(index), "Description": {"Hostname": name}, "Spec": {"Availability": "active", "Role": role},
     "Status": {"State": "ready", "Addr": f"10.0.1.{10 + index}"}}
    for index, (name, role) in enumerate([("manager-01", "manager"), ("worker-01", "worker"),
                                          ("worker-02", "worker"), ("worker-03", "worker")], 1)
]
SERVICES = [
    {"ID": identifier(10 + index), "Version": {"Index": 1}, "Spec": {
        "Name": name, "Labels": {"com.docker.stack.namespace": stack},
        "Mode": {"Replicated": {"Replicas": desired}}, "TaskTemplate": {"ContainerSpec": {"Image": image}},
        "EndpointSpec": {"Ports": [{"PublishedPort": 8080, "TargetPort": 80, "Protocol": "tcp"}]}},
     "ServiceStatus": {"RunningTasks": running, "DesiredTasks": desired}}
    for index, (name, stack, image, running, desired) in enumerate([
        ("gateway", "edge", "traefik:v3.3", 2, 2), ("web", "frontend", "nginx:1.27-alpine", 3, 3),
        ("api", "backend", "ghcr.io/example/api:2.8.1", 4, 4), ("queue-worker", "backend", "redis:7.4-alpine", 1, 2),
    ], 1)
]
TASKS = [{"ID": identifier(30 + index), "ServiceID": service["ID"], "NodeID": NODES[index % 4]["ID"],
          "Status": {"State": "preparing" if index == 4 else "running",
                     "ContainerStatus": {} if index == 4 else {"ContainerID": identifier(59 + index)}}, "DesiredState": "running"}
         for index, service in enumerate(SERVICES, 1)]
NETWORKS = [
    {"Id": identifier(40 + index), "Name": name, "Scope": scope, "Driver": driver, "Ingress": name == "ingress",
     "IPAM": {"Driver": "default", "Config": [{"Subnet": subnet}]}, "Containers": {}}
    for index, (name, scope, driver, subnet) in enumerate([
        ("frontend_default", "swarm", "overlay", "10.42.0.0/24"), ("ingress", "swarm", "overlay", "10.0.0.0/24"),
        ("docker_gwbridge", "local", "bridge", "172.18.0.0/16")
    ], 1)
]
for network in NETWORKS:
    if network['Name'].endswith('_default'):
        network['Labels'] = {'com.docker.stack.namespace': network['Name'].removesuffix('_default')}
SERVICES[1]['Spec']['TaskTemplate']['ContainerSpec']['Mounts'] = [{'Type': 'volume', 'Source': 'frontend_uploads', 'Target': '/uploads'}]
SERVICES[1]['Spec']['TaskTemplate']['Networks'] = [{'Target': NETWORKS[0]['Id']}]

CONTAINERS = [{"Id": identifier(60), "Names": ["edge_gateway.1"], "Image": "traefik:v3.3",
               "State": "running", "Status": "Up 3 hours"}]


def demo_docker(path, method="GET", body=None, *, binary=False, socket_path=None):
    path = urlsplit(path).path
    if path == "/info":
        return {"Name": "production-swarm", "Swarm": {"ControlAvailable": True, "LocalNodeState": "active", "NodeID": NODES[0]["ID"]}}
    if path.endswith("/logs"):
        return b"Demo mode: live logs are available on a connected Docker engine.\n"
    inventories = {"/configs": [], "/secrets": [], "/nodes": NODES, "/services": SERVICES, "/tasks": TASKS, "/networks": NETWORKS, "/containers/json": CONTAINERS}
    if path in inventories:
        return deepcopy(inventories[path])
    pieces = path.strip("/").split("/")
    if len(pieces) >= 2:
        inventory = inventories.get("/" + pieces[0], CONTAINERS if pieces[0] == "containers" else [])
        item = next((item for item in inventory if (item.get("ID") or item.get("Id")) == pieces[1]), None)
        if item is not None and method == "GET":
            result = deepcopy(item)
            if pieces[0] == "containers" and pieces[-1] == "json":
                result.update(Name=item["Names"][0], State={"Status": item["State"]})
            return result
        if item is not None and method == "POST" and pieces[-1] == "update":
            item["Spec"] = deepcopy(body)
            if "ServiceStatus" in item:
                replicas = body["Mode"]["Replicated"]["Replicas"]
                item["ServiceStatus"].update(RunningTasks=replicas, DesiredTasks=replicas)
            return None
    raise OperationError("Resource not present in the demo.", 404)
