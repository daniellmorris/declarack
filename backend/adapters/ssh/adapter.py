from pathlib import Path
import shlex

from backend.adapters_support import command_arguments, decode_output, run_command, validate_command
from backend.dashboard_core import ConfigError, OperationError
from backend.ssh_transport import ssh_arguments


def validate(binding, schema):
    validate_command(binding, schema)
    if binding.get("script") not in (None, "host_metrics"):
        raise ConfigError("Unknown SSH collector script.")


def execute(target, binding, inputs):
    script = b""
    if binding.get("script") == "host_metrics":
        source = Path(__file__).resolve().parents[2] / "node_agent.py"
        script = source.read_bytes().split(b'if __name__ == "__main__":')[0] + b'\nprint(json.dumps(metrics(local=True)))\n'
    if len(str(inputs.get("command", "")).encode()) > 4096:
        raise OperationError("SSH commands are limited to 4096 bytes.")
    command = shlex.join(command_arguments(binding, inputs))
    raw = run_command([*target, command], script=script)
    return decode_output(raw, binding.get("output", "json"))


def register(registry, services):
    registry.connection("ssh", ssh_arguments, lambda target: "ssh", lambda target: run_command([*target, "true"]))
    registry.executor("ssh.exec", "ssh", validate, execute)
