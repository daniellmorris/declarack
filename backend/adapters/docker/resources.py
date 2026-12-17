"""Engine inventory and Swarm config/secret resources."""

import base64
import binascii
import re

from backend.adapters.docker.validation import NAME, RESOURCE_ID, text_field, valid_name
from backend.api_support import ApiError
from backend.compatibility import is_worker


class DockerResources:
    def __init__(self, context, client):
        self.context, self.client = context, client
        self.demo_resources = {"configs": {}, "secrets": {}}

    def state(self):
        if self.context.demo:
            return {"mode": "demo"}
        info = self.client.request("/info")
        swarm = info.get("Swarm", {})
        live = swarm.get("ControlAvailable")
        nodes = self.client.request("/nodes") if live else []
        services = self.client.request("/services?status=true") if live else []
        tasks = self.client.request("/tasks") if live else []
        containers = self.client.request("/containers/json?all=true")
        # Environment variables, mounts and labels can contain credentials.
        clean_services = []
        for service in services:
            spec = service["Spec"]
            if is_worker(spec.get("Labels", {})):
                continue
            template = spec["TaskTemplate"].get("ContainerSpec", {})
            clean_services.append(
                {
                    "ID": service["ID"],
                    "ServiceStatus": service.get("ServiceStatus"),
                    "Spec": {
                        "Name": spec["Name"],
                        "Mode": spec["Mode"],
                        "Labels": {
                            "com.docker.stack.namespace": spec.get("Labels", {}).get(
                                "com.docker.stack.namespace"
                            )
                        },
                        "TaskTemplate": {
                            "ContainerSpec": {"Image": template.get("Image", "")}
                        },
                    },
                }
            )
        service_ids = {service["ID"] for service in clean_services}
        tasks = [task for task in tasks if task.get("ServiceID") in service_ids]
        return {
            "mode": "swarm" if live else "docker",
            "name": info.get("Name"),
            "swarmState": swarm.get("LocalNodeState"),
            "nodes": [
                {
                    "ID": n["ID"],
                    "Description": {
                        "Hostname": n.get("Description", {}).get("Hostname")
                    },
                    "Spec": {k: n["Spec"].get(k) for k in ("Role", "Availability")},
                    "Status": n["Status"],
                    "ManagerStatus": n.get("ManagerStatus"),
                }
                for n in nodes
            ],
            "services": clean_services,
            "tasks": [
                {
                    k: task.get(k)
                    for k in (
                        "ID",
                        "ServiceID",
                        "NodeID",
                        "Slot",
                        "Status",
                        "DesiredState",
                    )
                }
                for task in tasks
            ],
            "containers": [
                {k: c.get(k) for k in ("Id", "Names", "Image", "State", "Status")}
                for c in containers
            ],
        }

    def network_fields(self, network):
        return {
            "id": network["Id"],
            "Id": network["Id"],
            "name": network["Name"],
            "driver": network["Driver"],
            "scope": network["Scope"],
            "stack": (network.get("Labels") or {}).get("com.docker.stack.namespace"),
            "ingress": network.get("Ingress", False),
            "internal": network.get("Internal", False),
            "attachable": network.get("Attachable", False),
            "ipv6": network.get("EnableIPv6", False),
            "ipamDriver": (network.get("IPAM") or {}).get("Driver"),
            "subnets": [
                {
                    "subnet": item.get("Subnet"),
                    "gateway": item.get("Gateway"),
                    "range": item.get("IPRange"),
                }
                for item in (network.get("IPAM") or {}).get("Config") or []
            ],
        }

    def networks(self):
        return {
            "items": [
                self.network_fields(network)
                for network in self.client.request("/networks")
            ]
        }

    def network_detail(self, network_id, call=None):
        if not re.fullmatch(r"[a-z0-9]{12,64}", network_id):
            raise ApiError("Unknown network.", 404)
        call = call or self.client.request
        network = call("/networks/" + network_id)
        detail = self.network_fields(network)
        detail["containers"] = [
            {
                "id": item_id,
                "name": item.get("Name") or item_id,
                "ipv4": item.get("IPv4Address"),
                "ipv6": item.get("IPv6Address"),
            }
            for item_id, item in (network.get("Containers") or {}).items()
        ]
        detail["services"] = []
        if detail["scope"] == "swarm" and call("/info").get("Swarm", {}).get(
            "ControlAvailable"
        ):
            for service in call("/services"):
                spec = service["Spec"]
                if is_worker(spec.get("Labels")):
                    continue
                targets = {
                    item.get("Target")
                    for item in (spec.get("TaskTemplate", {}).get("Networks") or [])
                    + (spec.get("Networks") or [])
                }
                targets.update(
                    item.get("NetworkID")
                    for item in (service.get("Endpoint") or {}).get("VirtualIPs") or []
                )
                if detail["id"] in targets or detail["name"] in targets:
                    detail["services"].append(
                        {"id": service["ID"], "name": spec["Name"]}
                    )
        return detail

    def logs(self, kind, item_id):
        if kind not in ("services", "containers") or not RESOURCE_ID.fullmatch(item_id):
            raise ApiError("Unknown resource.", 404)
        raw = self.client.request(
            f"/{kind}/{item_id}/logs?stdout=true&stderr=true&timestamps=true&tail=100",
            binary=True,
        )
        return {"logs": self.client.log_text(raw)}


    def update(self, kind, item_id, action, body):
        if (kind, action) not in (
            ("services", "scale"),
            ("nodes", "availability"),
        ) or not RESOURCE_ID.fullmatch(item_id):
            raise ApiError("Unknown resource action.", 404)
        self.client.manager()
        return self.apply_docker_update(
            self.client.request, kind, item_id, action, body
        )

    def apply_docker_update(self, call, kind, item_id, action, body):
        target = f"/{kind}/{item_id}"
        item = call(target)
        if "version" in body and body["version"] != item["Version"]["Index"]:
            raise ApiError("This service changed. Review it again before applying.", 409)
        spec = item["Spec"]
        if action == "scale":
            replicas = body.get("replicas")
            if (
                type(replicas) is not int
                or not 0 <= replicas <= 1000
                or "Replicated" not in spec["Mode"]
            ):
                raise ApiError("Choose 0 to 1000 replicas for a replicated service.")
            spec["Mode"]["Replicated"]["Replicas"] = replicas
        elif action == "restart":
            spec["TaskTemplate"]["ForceUpdate"] = (
                spec["TaskTemplate"].get("ForceUpdate", 0) + 1
            )
        else:
            availability = body.get("availability")
            if availability not in ("active", "pause", "drain"):
                raise ApiError("Invalid node availability.")
            spec["Availability"] = availability
        call(f"{target}/update?version={item['Version']['Index']}", "POST", spec)
        return {"ok": True}

    def resources(self, kind, body=None):
        if kind not in self.demo_resources:
            raise ApiError("Unknown resource type.", 404)
        self.client.manager()
        if body is not None:
            name = valid_name(body.get("name"))
            if "base64" in body:
                encoded = text_field(body, "base64", 700 * 1024)
                try:
                    payload = base64.b64decode(encoded, validate=True)
                except binascii.Error as exc:
                    raise ApiError("Invalid file data.") from exc
            else:
                payload = text_field(body, "data", 500 * 1024).encode()
            if not 0 < len(payload) <= 500 * 1024:
                raise ApiError("Provide between 1 byte and 500 KiB of content.")
            encoded = base64.b64encode(payload).decode()
            if self.context.demo:
                matching = self.demo_resources[kind]
                if name in matching:
                    raise ApiError("Name already exists.", 409)
                matching[name] = {
                    "ID": name,
                    "Spec": {
                        "Name": name,
                        **({"Data": encoded} if kind == "configs" else {}),
                    },
                }
            else:
                self.client.request(
                    f"/{kind}/create", "POST", {"Name": name, "Data": encoded}
                )
            return {"ok": True}, 201
        items = (
            list(self.demo_resources[kind].values())
            if self.context.demo
            else self.client.request(f"/{kind}")
        )
        usage = {}
        if not self.context.demo:
            for service in self.client.request("/services"):
                template = service["Spec"]["TaskTemplate"].get("ContainerSpec", {})
                for ref in template.get(kind.capitalize(), []) or []:
                    usage.setdefault(
                        ref.get("ConfigID" if kind == "configs" else "SecretID"), []
                    ).append(service["Spec"]["Name"])
        return {
            "items": [
                {
                    "id": item["ID"],
                    "name": item["Spec"]["Name"],
                    "created": item.get("CreatedAt"),
                    "usedBy": usage.get(item["ID"], []),
                }
                for item in items
            ]
        }

    def resource(self, kind, item_id, remove=False):
        if kind not in self.demo_resources or not (
            NAME.fullmatch(item_id)
            if self.context.demo
            else RESOURCE_ID.fullmatch(item_id)
        ):
            raise ApiError("Unknown resource.", 404)
        self.client.manager()
        removing = remove
        if removing:
            if self.context.demo:
                self.demo_resources[kind].pop(item_id, None)
            else:
                self.client.request(f"/{kind}/{item_id}", "DELETE")
            return {"ok": True}
        if kind == "secrets":
            raise ApiError("Docker does not return secret values.", 404)
        item = (
            self.demo_resources[kind].get(item_id)
            if self.context.demo
            else self.client.request(f"/{kind}/{item_id}")
        )
        if not item:
            raise ApiError("Config not found.", 404)
        data = base64.b64decode(item["Spec"].get("Data", ""))
        try:
            return {"data": data.decode()}
        except UnicodeDecodeError:
            return {"base64": base64.b64encode(data).decode()}
