
from backend.adapters.docker.credentials import docker_config, prepare_credentials
from backend.adapters_support import (
    request_body,
    request_path,
    run_command,
    validate_request,
)
from backend.configuration_types import absolute
from backend.errors import ConfigError, OperationError
from backend.ssh_transport import TunnelSpec, docker_socket


def prepare(settings):
    if type(settings.get("swarm", False)) is not bool:
        raise ConfigError("swarm must be a boolean.")
    target = dict(settings)
    if "host_root" in target:
        absolute(target["host_root"], "Compose host filesystem mount")
    if "stack_root" in target:
        absolute(target["stack_root"], "Stack source root")
    if "ssh_tunnel" in target:
        if "socket" in target:
            raise ConfigError("Choose a Docker socket or a managed SSH tunnel.")
        target["ssh_tunnel"] = TunnelSpec.from_settings({**target["ssh_tunnel"], "_credentials": target.get("_credentials")})
    else:
        absolute(target.get("socket"), "Docker socket")
    return prepare_credentials(target)


def register(registry, services):
    def probe(target):
        info = services["docker_request"]("/info", socket_path=docker_socket(target))
        if target.get("swarm") and not info.get("Swarm", {}).get("ControlAvailable"):
            raise OperationError("This target must be an active Swarm manager.", 409)

    def bind_target(target, name, config):
        return {**target, '_storage': name}
    registry.connection("docker_socket", prepare, lambda target: "docker_swarm" if target.get("swarm") else "docker_standalone", probe, bind=bind_target)

    def execute(target, binding, inputs):
        if target.get("swarm"):
            probe(target)
        logs = binding.get("output") == "docker_logs"
        result = services["docker_request"](request_path(binding, inputs), binding.get("method", "GET"),
                                            request_body(binding, inputs), socket_path=docker_socket(target), binary=logs)
        if logs:
            return {"logs": services["docker_log_text"](result).encode()[-65536:].decode(errors="replace")}
        fields = binding.get("fields")
        if not fields or result is None:
            return result

        def project(item):
            value = {key: item[key] for key in fields if key in item}
            if binding.get("projection") == "services":
                spec = item["Spec"]
                task = spec.get("TaskTemplate", {})
                value["Spec"] = {
                    "Name": spec["Name"], "Mode": spec.get("Mode"), "EndpointSpec": spec.get("EndpointSpec"),
                    "TaskTemplate": {"ContainerSpec": {"Image": task.get("ContainerSpec", {}).get("Image")},
                                     "Placement": task.get("Placement"), "Resources": task.get("Resources")},
                }
            elif binding.get("projection") == "nodes":
                value["Description"] = {"Hostname": item.get("Description", {}).get("Hostname")}
                value["Spec"] = {key: item["Spec"].get(key) for key in ("Role", "Availability")}
            return value

        return [project(item) for item in result] if isinstance(result, list) else project(result)

    def volume_action(target, binding, inputs):
        response = services["docker_request"]
        call = lambda path, method="GET", body=None: response(path, method, body, socket_path=docker_socket(target))
        return services["agent_run"](binding["operation"], inputs.get("name"), call)

    def validate_volume(binding, schema):
        if binding.get("operation") not in ("volumes", "volume-sizes", "volume-create", "volume-remove", "volume-inspect"):
            raise ConfigError("Unknown Docker volume operation.")

    registry.executor("docker.request", "docker_socket", validate_request, execute)
    registry.executor("docker.volumes", "docker_socket", validate_volume, volume_action)

    from backend.terminal_sessions import terminals

    def validate_terminal(binding, schema):
        if binding.get("operation") not in ("open", "read", "write", "resize", "close"):
            raise ConfigError("Unknown terminal operation.")

    def terminal(target, binding, inputs):
        if services.get("demo_mode"):
            raise OperationError("Interactive terminals are unavailable in demo mode.", 409)
        from backend.adapters.docker.terminal import exec_command
        from backend.dashboard_core import CURRENT_TARGET
        socket = docker_socket(target)
        command = exec_command(socket, inputs) if binding['operation'] == 'open' else None
        return terminals.run((CURRENT_TARGET.get(), socket), binding["operation"], inputs, command=command)

    registry.executor("docker.terminal", "docker_socket", validate_terminal, terminal)

    def validate_pull(binding, schema):
        if schema.get("reference", {}).get("type") != "string":
            raise ConfigError("Image pull requires a reference input.")

    def pull_failure(detail):
        detail = detail.lower()
        if any(pattern in detail for pattern in (
            "unauthorized", "authentication required", "access denied",
            "pull access denied", "insufficient_scope",
        )):
            return "The registry denied the image pull. Check the image name and the registry credentials configured for this target."
        if "manifest unknown" in detail or "manifest not found" in detail:
            return "The registry could not find this image tag or digest. Check the image reference."
        return "Docker could not pull the image. Check the image reference, registry connectivity, and target credentials."

    def pull(target, binding, inputs):
        if services.get("demo_mode"):
            raise OperationError("Image pulls are unavailable in demo mode.", 409)
        reference = inputs["reference"]
        if not reference or reference.startswith("-") or any(c.isspace() for c in reference):
            raise OperationError("Enter an image repository with an optional tag or digest.")
        import os
        with docker_config(target) as directory:
            return {"output": run_command(["docker", "--host", "unix://" + docker_socket(target), "image", "pull", reference], timeout=120,
                                           env={"PATH":os.environ["PATH"],"DOCKER_CONFIG":directory},
                                           classify_failure=pull_failure).decode(errors="replace")}

    registry.executor("docker.pull", "docker_socket", validate_pull, pull)

    from backend.adapters.docker.cleanup import register as register_cleanup
    register_cleanup(registry, services)

    from backend.adapters.docker.recreate import register as register_recreate
    register_recreate(registry, services)

    from backend.adapters.docker.volume_files import register as register_files
    register_files(registry, services)

    from backend.adapters.docker.compose import register as register_compose
    register_compose(registry, services)
