"""Swarm overview and resource workflow dispatch."""

import json
from urllib.parse import urlencode

from backend.adapters.docker.validation import valid_name
from backend.api_support import ApiError
from backend.compatibility import is_worker
from backend.demo_data import demo_docker


class SwarmWorkflows:
    def __init__(self, context, client, resources, stacks):
        self.context, self.client = context, client
        self.resources, self.stacks = resources, stacks

    def swarm_feature(self, target, operation, values):
        with self.context.use_target(target):
            if operation in ("tasks.list", "tasks.inspect"):
                from backend.adapters.swarm.inventory import task_inventory
                call = demo_docker if self.context.demo else self.client.request
                if not self.context.demo:
                    self.client.manager()
                return task_inventory(call, values.get("id"))
            if operation == "services.rollout":
                if self.context.demo:
                    return demo_docker("/services/" + values["id"])
                self.client.manager()
                identifier = values["id"]
                service = self.client.request("/services/" + identifier)
                query = urlencode({"status": "true", "filters": json.dumps({"id": [identifier]})})
                status = self.client.request("/services?" + query)
                if status:
                    service["ServiceStatus"] = status[0].get("ServiceStatus")
                return {key: service[key] for key in (
                    "ID", "Version", "Spec", "PreviousSpec", "UpdateStatus", "ServiceStatus",
                ) if key in service}
            if operation == "overview":
                if self.context.demo:
                    services, nodes, tasks = (
                        demo_docker("/services"),
                        demo_docker("/nodes"),
                        demo_docker("/tasks"),
                    )
                else:
                    self.client.manager()
                    services, nodes, tasks = (
                        self.client.request("/services?status=true"),
                        self.client.request("/nodes"),
                        self.client.request("/tasks"),
                    )
                services = [
                    item
                    for item in services
                    if not is_worker(item["Spec"].get("Labels"))
                ]
                service_names = {item["ID"]: item["Spec"]["Name"] for item in services}
                node_names = {
                    item["ID"]: item.get("Description", {}).get("Hostname")
                    or item["ID"]
                    for item in nodes
                }
                status_rows = sorted(
                    (task for task in tasks if task["ServiceID"] in service_names),
                    key=lambda task: task["Status"].get("Timestamp", ""),
                    reverse=True,
                )[:5]
                service_statuses = [
                    item.get("ServiceStatus") or {} for item in services
                ]
                return {
                    "services": len(services),
                    "nodes": len(nodes),
                    "stacks": len(
                        {
                            name
                            for item in services
                            if (
                                name := (item["Spec"].get("Labels") or {}).get(
                                    "com.docker.stack.namespace"
                                )
                            )
                        }
                    ),
                    "running": sum(
                        task["Status"]["State"] == "running"
                        and task["ServiceID"] in service_names
                        for task in tasks
                    ),
                    "workloads": [
                        {
                            "id": item["ID"],
                            "name": item["Spec"]["Name"],
                            "running": (item.get("ServiceStatus") or {}).get(
                                "RunningTasks"
                            ),
                            "desired": (item.get("ServiceStatus") or {}).get(
                                "DesiredTasks"
                            ),
                        }
                        for item in services[:5]
                    ],
                    "behind": sum(
                        item.get("RunningTasks", 0) < item.get("DesiredTasks", 0)
                        for item in service_statuses
                    ),
                    "ready": sum(item["Status"]["State"] == "ready" for item in nodes),
                    "recent_tasks": [
                        {
                            "id": task["ID"],
                            "service": service_names[task["ServiceID"]],
                            "node": node_names.get(task.get("NodeID"), "Unassigned"),
                            "state": task["Status"]["State"],
                            "desired": task["DesiredState"],
                        }
                        for task in status_rows
                    ],
                    "members": [
                        {
                            "id": item["ID"],
                            "name": item.get("Description", {}).get("Hostname")
                            or item["ID"],
                            "role": item["Spec"]["Role"],
                            "state": item["Status"]["State"],
                        }
                        for item in nodes[:5]
                    ],
                }
            if operation in ("services.containers", "stacks.resources"):
                from backend.adapters.swarm.inventory import (
                    service_containers,
                    stack_resources,
                )

                call = demo_docker if self.context.demo else self.client.request
                if not self.context.demo:
                    self.client.manager()
                return (
                    service_containers(call, values["id"])
                    if operation == "services.containers"
                    else stack_resources(call, valid_name(values["name"]))
                )
            if operation == "networks.inspect":
                return self.resources.network_detail(
                    values["id"],
                    call=demo_docker if self.context.demo else self.client.request,
                )
            if operation == 'stacks.credentials':
                return {'items':[{'id':name,'label':name+' ('+profile['host']+')'} for name,profile in target.get('git_credentials',{}).items()]}
            if operation in ("stacks.list", "stacks.inspect"):
                saved = {
                    item["name"]: item for item in self.stacks.stack_sources()["items"]
                }
                if self.context.demo:
                    deployed = {"edge", "frontend", "backend"}
                else:
                    self.client.manager()
                    deployed = {
                        stack
                        for service in self.client.request("/services")
                        if (
                            stack := (service["Spec"].get("Labels") or {}).get(
                                "com.docker.stack.namespace"
                            )
                        )
                    }
                if operation == "stacks.inspect":
                    name = valid_name(values["name"])
                    return {
                        **saved.get(name, {"name": name}),
                        "running": name in deployed,
                        "saved": name in saved,
                        "registryCredentials":list(target.get("registry_credentials",{})),
                    }
                return {
                    "items": [
                        {**saved.get(name, {"name": name}), "running": name in deployed}
                        for name in sorted(deployed | saved.keys())
                    ]
                }
            if operation == "stacks.save":
                return self.stacks.save_stack(values["name"], values)
            if operation.startswith("stacks."):
                return self.stacks.stack_operation(
                    values["name"], operation.partition(".")[2], values
                )
            kind, _, action = operation.partition(".")
            if action == "list":
                return self.resources.resources(kind)
            if action == "create":
                return self.resources.resources(kind, values)[0]
            if action == "remove":
                return self.resources.resource(kind, values["id"], remove=True)
            if action == "inspect":
                item = next(
                    (
                        entry
                        for entry in self.resources.resources(kind)["items"]
                        if entry["id"] == values["id"]
                    ),
                    None,
                )
                if not item:
                    raise ApiError("Resource not found.", 404)
                return {
                    **item,
                    **(
                        self.resources.resource(kind, values["id"], remove=False)
                        if kind == "configs"
                        else {}
                    ),
                }
            raise ApiError("Unknown workflow operation.", 404)
