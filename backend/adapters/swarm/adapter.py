from concurrent.futures import ThreadPoolExecutor

from backend.adapters.docker import runtime
from backend.adapters.docker.identifiers import DOCKER_ID, constrained
from backend.adapters_support import command_arguments, validate_command
from backend.errors import ConfigError, OperationError
from backend.ssh_transport import docker_socket


def validate(binding, schema):
    validate_command(binding, schema)
    if binding.get("mount_profile") not in ("docker_socket", "host_metrics", "none"):
        raise ConfigError("Unknown Swarm job mount profile.")
    if binding.get("all_nodes") and binding.get("write"):
        raise ConfigError("All-node jobs are available for reads only.")
    if (not binding.get("all_nodes") and not constrained(schema.get("node_id", {}), DOCKER_ID)) or (binding.get("all_nodes") and schema.get("node_id", {}).get("type") != "string"):
        raise ConfigError("Swarm jobs require a node_id input.")


def annotate(result, record):
    if not isinstance(result, dict):
        return result
    if isinstance(result.get("items"), list):
        return {**result, "items": [{**item, **record} if isinstance(item, dict) else item for item in result["items"]]}
    return {**result, **record}


def register(registry, services):
    def execute(target, binding, inputs):
        socket_path = docker_socket(target)
        call = lambda path, method="GET", body=None, **kwargs: services["docker_request"](path, method, body, socket_path=socket_path, **kwargs)
        info = call("/info")
        if not info.get("Swarm", {}).get("ControlAvailable"):
            raise OperationError("This target must be an active Swarm manager.", 409)
        manager_id = info.get("Swarm", {}).get("NodeID")
        identifier = manager_id if inputs["node_id"] == "manager" else inputs["node_id"]
        if identifier != "all":
            if not isinstance(identifier, str) or not DOCKER_ID.fullmatch(identifier):
                raise OperationError("Invalid node ID.")
            node = call("/nodes/" + identifier)
            record = {"node_id": identifier, "node_name": node.get("Description", {}).get("Hostname", identifier), "manager_engine": identifier == manager_id}
            result = services["swarm_exec"](call, target, identifier, binding, command_arguments(binding, {**inputs, "node_id": identifier}))
            return annotate(result, record)
        if not binding.get("all_nodes"):
            raise OperationError("Select a single node.")
        nodes = call("/nodes")

        def run(node):
            node_id = node["ID"]
            record = {"node_id": node_id, "node_name": node.get("Description", {}).get("Hostname", node_id), "manager_engine": node_id == manager_id}
            try:
                command = command_arguments(binding, {**inputs, "node_id": node_id})
                result = services["swarm_exec"](call, target, node_id, binding, command)
                return {**record, "result": annotate(result, record)}
            except OperationError as exc:
                return {**record, "error": str(exc), "status": exc.status}
        with ThreadPoolExecutor(max_workers=3) as pool:
            return {"nodes": list(pool.map(run, nodes))}

    mutations = {"scale": "services", "restart": "services", "availability": "nodes"}

    def validate_update(binding, schema):
        if binding.get("action") not in mutations or not constrained(schema.get("id", {}), DOCKER_ID):
            raise ConfigError("Invalid versioned Swarm update definition.")

    def update(target, binding, inputs):
        socket_path = docker_socket(target)

        def call(path, method="GET", body=None):
            return services["docker_request"](path, method, body, socket_path=socket_path)
        if not call("/info").get("Swarm", {}).get("ControlAvailable"):
            raise OperationError("This target must be an active Swarm manager.", 409)
        action = binding["action"]
        return runtime.resources.apply_docker_update(call, mutations[action], inputs["id"], action, inputs)

    registry.executor("swarm.exec", "docker_socket", validate, execute)
    registry.executor("swarm.update", "docker_socket", validate_update, update)

    workflows = {"tasks.list", "tasks.inspect", "services.containers", "stacks.resources", "overview", "networks.inspect", "stacks.list", "stacks.inspect", "stacks.save",
                 "stacks.credentials", "stacks.preview", "stacks.validate", "stacks.deploy", "stacks.remove", "stacks.volumes",
                 *(f"{kind}.{action}" for kind in ("configs", "secrets") for action in ("list", "inspect", "create", "remove"))}

    def validate_workflow(binding, schema):
        if binding.get("handler") not in workflows:
            raise ConfigError("Unknown Swarm workflow handler.")

    registry.executor("swarm.workflow", "docker_socket", validate_workflow,
                      lambda target, binding, inputs: runtime.workflows.swarm_feature(target, binding["handler"], inputs))

    from backend.adapters.swarm.management import register as register_management
    register_management(registry, services)

    from backend.adapters.swarm.terminal import sessions

    def validate_terminal(binding, schema):
        if binding.get("operation") not in ("open", "read", "write", "resize", "close"):
            raise ConfigError("Unknown Swarm terminal operation.")

    def terminal(target, binding, inputs):
        if services.get("demo_mode"):
            raise OperationError("Worker terminals are unavailable in demo mode.", 409)
        socket_path = docker_socket(target)
        call = lambda path, method="GET", body=None: services["docker_request"](path, method, body, socket_path=socket_path)
        return sessions.run(call, target, socket_path, binding["operation"], inputs)

    registry.executor("swarm.terminal", "docker_socket", validate_terminal, terminal)
