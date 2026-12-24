import shlex
from pathlib import Path

from backend import host_metrics
from backend.adapters.ssh import diagnostics
from backend.adapters_support import (
    command_arguments,
    decode_output,
    run_command,
    validate_command,
)
from backend.errors import ConfigError, OperationError
from backend.ssh_transport import ssh_arguments


def validate(binding, schema):
    validate_command(binding, schema)
    if binding.get("script") not in (None, "host_metrics"):
        raise ConfigError("Unknown SSH collector script.")


def execute(target, binding, inputs):
    script = b""
    if binding.get("script") == "host_metrics":
        source = Path(host_metrics.__file__)
        script = source.read_bytes() + b"\nimport json\nprint(json.dumps(metrics(local=True)))\n"
    if len(str(inputs.get("command", "")).encode()) > 4096:
        raise OperationError("SSH commands are limited to 4096 bytes.")
    command = shlex.join(command_arguments(binding, inputs))
    raw = run_command([*target, command], script=script)
    return decode_output(raw, binding.get("output", "json"))


def register(registry, services):
    registry.connection("ssh", ssh_arguments, lambda target: "ssh", diagnostics.probe)
    registry.executor("ssh.exec", "ssh", validate, execute)
    registry.executor("ssh.systemd", "ssh", diagnostics.validate, diagnostics.execute)
    from backend.dashboard_core import CURRENT_TARGET
    from backend.terminal_sessions import terminals
    def validate_terminal(binding, schema):
        if binding.get('operation') not in ('open', 'read', 'write', 'resize', 'close'):
            raise ConfigError('Unknown terminal operation.')
    def terminal(target, binding, inputs):
        command = None
        if binding['operation'] == 'open':
            args = ['-tt' if part == '-T' else part for part in target]
            command = [*args, shlex.join([inputs['shell']])]
        return terminals.run(('ssh', CURRENT_TARGET.get(), tuple(target)), binding['operation'], inputs, command=command)
    registry.executor('ssh.terminal', 'ssh', validate_terminal, terminal)
