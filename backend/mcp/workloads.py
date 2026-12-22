"""Target-scoped workload tools backed by the built-in Docker operations."""

import hashlib
import json
import time
from uuid import uuid4

from backend.errors import OperationError
from backend.input_schema import arguments
from backend.operation_runs import Step
from backend.ssh_transport import isolated_tunnels

SWARM, STANDALONE = "docker_swarm", "docker_standalone"
REVIEWS = {
    "stack": (SWARM, "stacks.preview", "stacks.deploy"),
    "compose": (STANDALONE, "compose.preview", "compose.up"),
}
SERVICE_OPERATIONS = {
    action: f"swarm.services.{action}" for action in ("scale", "restart", "rollback")
}
SERVICE_SCOPES = tuple(f"service_{action}" for action in SERVICE_OPERATIONS)
OPERATION_PREFIX = "operation:"
DEDICATED = set(SERVICE_OPERATIONS.values()) | {
    apply for _, _, apply in REVIEWS.values()
}


def configured_operations(dashboard, target):
    return sorted(dashboard.targets[target][3].keys() - DEDICATED)


INVENTORY = {
    "stacks": ("stacks.list", ("name", "type", "running", "saved")),
    "compose": (
        "compose.list",
        ("name", "type", "status", "saved", "managementStatus", "sourceAvailable"),
    ),
    "services": (
        "swarm.services.list",
        ("ID", "Version", "ServiceStatus", "UpdateStatus"),
    ),
    "tasks": (
        "swarm.tasks.list",
        ("ID", "TaskName", "NodeName", "ServiceName", "DesiredState", "Slot"),
    ),
    "nodes": ("swarm.nodes.list", ("ID", "ManagerStatus")),
    "containers": (
        "containers.list",
        ("Id", "Names", "Image", "State", "Status", "Created", "node_id", "node_name"),
    ),
    "networks": (
        "networks.list",
        ("Id", "Name", "Driver", "Scope", "node_id", "node_name"),
    ),
    "volumes": ("volumes.list", ("name", "driver", "scope", "node_id", "node_name")),
}
DETAILS = {
    "stacks": ("stacks.inspect", "name"),
    "compose": ("compose.inspect", "name"),
    "services": ("swarm.services.edit_info", "id"),
    "nodes": ("swarm.nodes.edit_info", "id"),
    "tasks": ("swarm.tasks.inspect", "id"),
    "containers": ("containers.inspect", "id"),
    "networks": ("networks.inspect", "id"),
    "volumes": ("volumes.raw", "name"),
}
REVIEW_TTL = 15 * 60


def target_grants(dashboard):
    if dashboard is None:
        return {}
    return {
        target: hashlib.sha256(
            json.dumps(settings, sort_keys=True, default=str).encode()
        ).hexdigest()
        for target, (settings, _, _, _) in dashboard.targets.items()
    }


def project(row, kind, fields):
    result = {key: row[key] for key in fields if key in row}
    if kind == "services":
        spec = row.get("Spec") or {}
        result.update(
            name=spec.get("Name"),
            image=(spec.get("TaskTemplate") or {})
            .get("ContainerSpec", {})
            .get("Image"),
        )
    if kind == "tasks":
        status = row.get("Status") or {}
        result.update(
            state=status.get("State"),
            container_id=(status.get("ContainerStatus") or {}).get("ContainerID"),
        )
    if kind == "nodes":
        spec = row.get("Spec") or {}
        result.update(
            name=(row.get("Description") or {}).get("Hostname"),
            role=spec.get("Role"),
            availability=spec.get("Availability"),
            state=(row.get("Status") or {}).get("State"),
        )
    return result


class Workloads:
    def __init__(self, run_store):
        self.run_store = run_store
        self.reviews = {}

    def execute(self, tool, args, dashboard, principal, grants, scopes=()):
        # The caller holds the configuration lock while authorizing and dispatching.
        allowed = {
            key
            for key, value in target_grants(dashboard).items()
            if grants.get(key) == value
        }
        if tool == "workload_targets":
            return {
                "targets": [
                    {
                        "id": key,
                        "label": dashboard.targets[key][0].get("label", key),
                        "provider": dashboard.targets[key][2],
                        "inventory": [
                            kind
                            for kind, (operation, _) in INVENTORY.items()
                            if operation in dashboard.targets[key][3]
                        ],
                        "service_actions": [
                            action
                            for action, operation in SERVICE_OPERATIONS.items()
                            if f"service_{action}" in scopes
                            and operation in dashboard.targets[key][3]
                        ],
                        "configured_operations": [
                            operation
                            for operation in configured_operations(dashboard, key)
                            if OPERATION_PREFIX + operation in scopes
                        ],
                        "deployment": [
                            kind
                            for kind, (provider, preview, apply) in REVIEWS.items()
                            if "workload_deploy" in scopes
                            and provider == dashboard.targets[key][2]
                            and {preview, apply} <= dashboard.targets[key][3].keys()
                        ],
                    }
                    for key in sorted(allowed)
                ]
            }
        now = time.monotonic()
        for identifier, review in list(self.reviews.items()):
            if review["expires"] <= now:
                del self.reviews[identifier]
        if tool in ("deployment_apply", "deployment_status", "operation_apply"):
            review = self.reviews.get(args["review_id"])
            if (
                not review
                or review["token"] != principal["mcp_hash"]
                or review["target"] not in allowed
            ):
                raise OperationError("Unknown or expired deployment review.", 404)
            if tool == "operation_apply":
                scope = review.get("operation_scope")
                if scope not in scopes:
                    raise OperationError(
                        "This token does not grant the reviewed operation.", 403
                    )
                self.consume(review, dashboard)
                result = dashboard.run(
                    review["target"], review["operation"], review["inputs"]
                )
                return {
                    "target": review["target"],
                    "operation": review["operation"],
                    "result": result,
                }
            if "operation_scope" in review:
                raise OperationError("Use operation_apply for this review.")
            if tool == "deployment_status":
                if not review.get("run_id"):
                    raise OperationError("This review has no deployment run.", 409)
                run = self.run_store().get(review["run_id"])
                return {
                    key: run[key]
                    for key in (
                        "id",
                        "target",
                        "status",
                        "started",
                        "finished",
                        "error",
                    )
                    if key in run
                }
            self.consume(review, dashboard)
            result = self.deploy(dashboard, review)
            review["run_id"] = result["run_id"]
            review["expires"] = now + 24 * 3600
            return result
        target = args["target"]
        if target not in allowed:
            raise OperationError(
                "This MCP token does not grant access to that target.", 403
            )
        provider = dashboard.targets[target][2]
        if tool == "workload_inventory":
            return self.inventory(
                dashboard, target, provider, args["kind"], args.get("node")
            )
        if tool == "workload_inspect":
            return self.inspect(dashboard, target, provider, args)
        if tool == "service_preview":
            action = args["action"]
            scope = f"service_{action}"
            if scope not in SERVICE_SCOPES or scope not in scopes:
                raise OperationError(
                    "This token does not grant that service action.", 403
                )
            operation = SERVICE_OPERATIONS[action]
            if provider != SWARM or operation not in dashboard.targets[target][3]:
                raise OperationError(
                    "This service action is unavailable on this target.", 404
                )
            service = dashboard.run(target, DETAILS["services"][0], {"id": args["id"]})
            inputs = {"id": service["ID"], "version": service["Version"]["Index"]}
            spec = service["Spec"]
            previous = service.get("PreviousSpec") or {}
            mode = spec.get("Mode", {}).get("Replicated")
            if action == "scale":
                if mode is None or "replicas" not in args:
                    raise OperationError(
                        "Provide replicas for a replicated Swarm service."
                    )
                inputs["replicas"] = args["replicas"]
                change = {
                    "replicas_before": mode.get("Replicas"),
                    "replicas_after": args["replicas"],
                }
            elif "replicas" in args:
                raise OperationError("Replicas is available for scaling only.")
            elif action == "rollback":
                if not previous:
                    raise OperationError(
                        "No previous service specification is available.", 409
                    )
                change = {
                    "current": self.service_summary(spec),
                    "previous": self.service_summary(previous),
                    "changed_fields": sorted(
                        key
                        for key in spec.keys() | previous.keys()
                        if spec.get(key) != previous.get(key)
                    ),
                }
            else:
                change = {
                    "effect": "Replace service tasks using the current update policy."
                }
            return self.operation_review(
                dashboard,
                target,
                principal,
                scope,
                operation,
                inputs,
                {"service": spec.get("Name"), "action": action, "change": change},
                now,
            )
        if tool in ("operation_schema", "operation_preview"):
            operation = args["operation"]
            scope = OPERATION_PREFIX + operation
            if scope not in scopes or operation not in configured_operations(
                dashboard, target
            ):
                raise OperationError(
                    "This token does not grant the configured operation on this target.",
                    403,
                )
            schema = dashboard.targets[target][3][operation].get("inputs", {})
            if tool == "operation_schema":
                return {"target": target, "operation": operation, "inputs": schema}
            return self.operation_review(
                dashboard,
                target,
                principal,
                scope,
                operation,
                args.get("inputs", {}),
                {},
                now,
            )
        kind = args["kind"]
        if kind not in REVIEWS or REVIEWS[kind][0] != provider:
            raise OperationError(
                "Choose a stack on Swarm or a project on standalone Docker."
            )
        _, preview, apply = REVIEWS[kind]
        if apply not in dashboard.targets[target][3]:
            raise OperationError("Deployment is unavailable on this target.", 404)
        name = args["name"]
        result = dashboard.run(target, preview, {"name": name})
        identifier = self.store_review(
            {
                "token": principal["mcp_hash"],
                "dashboard": dashboard,
                "target": target,
                "kind": kind,
                "name": name,
                "expires": now + REVIEW_TTL,
                "digest": result["digest"],
                "commit": result.get("commit"),
            }
        )
        return {
            "review_id": identifier,
            "target": target,
            "kind": kind,
            "name": name,
            "digest": result["digest"],
            "commit": result.get("commit"),
            "expires_in_seconds": REVIEW_TTL,
            "mode": "update" if kind == "stack" else "up",
            "source": result["yaml"],
        }

    @staticmethod
    def service_summary(spec):
        mode = spec.get("Mode", {})
        return {
            "image": spec.get("TaskTemplate", {}).get("ContainerSpec", {}).get("Image"),
            "mode": next(iter(mode), None),
            "replicas": (mode.get("Replicated") or {}).get("Replicas"),
        }

    @staticmethod
    def consume(review, dashboard):
        if review.get("used") or review["dashboard"] is not dashboard:
            raise OperationError("Create a fresh review before applying.", 409)
        review["used"] = True
        del review["dashboard"]

    def store_review(self, review):
        if len(self.reviews) >= 256:
            # Evict the oldest completed admission first. Pending reviews expire on their own.
            used = next(
                (key for key, value in self.reviews.items() if value.get("used")), None
            )
            if used is None:
                raise OperationError(
                    "Too many pending deployment reviews. Try again after they expire.",
                    429,
                )
            del self.reviews[used]
        identifier = uuid4().hex
        self.reviews[identifier] = review
        return identifier

    def operation_review(
        self, dashboard, target, principal, scope, operation, inputs, detail, now
    ):
        arguments(dashboard.targets[target][3][operation].get("inputs", {}), inputs)
        identifier = self.store_review(
            {
                "token": principal["mcp_hash"],
                "dashboard": dashboard,
                "target": target,
                "operation_scope": scope,
                "operation": operation,
                "inputs": inputs,
                "expires": now + REVIEW_TTL,
            }
        )
        return {
            "review_id": identifier,
            "target": target,
            "operation": operation,
            "expires_in_seconds": REVIEW_TTL,
            **detail,
        }

    def inspect(self, dashboard, target, provider, args):
        kind = args["kind"]
        if kind not in DETAILS:
            raise OperationError("Unknown workload detail type.")
        operation, key = DETAILS[kind]
        identifier, node = args["resource"], args.get("node")
        if ":" in identifier:
            raise OperationError("Pass the resource and node IDs separately.")
        if node and (
            provider != SWARM or kind not in ("containers", "networks", "volumes")
        ):
            raise OperationError(
                "Node selection is available for Swarm containers, networks and volumes."
            )
        inputs = {key: identifier}
        if provider == SWARM and kind == "volumes":
            if not node:
                raise OperationError(
                    "Provide the owning Swarm node ID for this volume."
                )
            inputs["node_id"] = node
        elif node:
            inputs[key] = node + ":" + identifier
        row = dashboard.run(target, operation, inputs)
        fields = INVENTORY[kind][1]
        if kind == "containers":
            fields += ("Name", "RestartCount")
            state = row.get("State")
            if isinstance(state, dict):
                row = {
                    **row,
                    "State": {
                        key: state[key]
                        for key in ("Status", "Running", "Paused", "ExitCode")
                        if key in state
                    },
                }
        if kind == "volumes":
            row = {
                **row,
                "name": row.get("Name"),
                "driver": row.get("Driver"),
                "scope": row.get("Scope"),
            }
        if kind == "networks":
            row = {
                **row,
                "Scope": row.get("Scope", row.get("scope")),
                "Driver": row.get("Driver", row.get("driver")),
            }
        return {"target": target, "kind": kind, "resource": project(row, kind, fields)}

    def inventory(self, dashboard, target, provider, kind, node):
        if kind not in INVENTORY:
            raise OperationError("Unknown workload inventory.")
        operation, fields = INVENTORY[kind]
        node_local = provider == SWARM and kind in ("containers", "networks", "volumes")
        if node and not node_local:
            raise OperationError(
                "Node selection is available for Swarm containers, networks and volumes."
            )
        data = dashboard.run(
            target, operation, {"node_id": node or "all"} if node_local else {}
        )
        if isinstance(data, dict) and "nodes" in data:
            nodes = data["nodes"]
            rows = [
                row for item in nodes for row in item.get("result", {}).get("items", [])
            ]
            errors = [
                {"node": item.get("node_name"), "error": item["error"]}
                for item in nodes
                if "error" in item
            ]
        else:
            rows = data.get("items", []) if isinstance(data, dict) else data
            errors = []
        return {
            "target": target,
            "kind": kind,
            "items": [project(row, kind, fields) for row in rows[:100]],
            "truncated": len(rows) > 100,
            "node_errors": errors,
        }

    def deploy(self, dashboard, review):
        target, name, kind = review["target"], review["name"], review["kind"]
        inputs = {"name": name, "digest": review["digest"]}
        operation = REVIEWS[kind][2]
        if kind == "stack":
            if review["commit"] is not None:
                inputs["commit"] = review["commit"]
            return dashboard.run(target, operation, {**inputs, "mode": "update"})
        return self.run_store().start(
            target=target,
            resource=f"compose:{target}:{name}",
            metadata={"operation": "compose-up", "source_name": name},
            steps=[
                Step(
                    "deploy",
                    "Apply reviewed Compose source",
                    lambda _: dashboard.run(target, operation, inputs),
                )
            ],
            execution_context=isolated_tunnels,
        )
