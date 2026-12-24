"""Recognize common OpenSSH failures and read a bounded systemd status."""

import re
import shlex

from backend.adapters_support import run_command
from backend.errors import ConfigError, OperationError

UNIT = re.compile(r"[A-Za-z0-9_.@:\\-]{1,240}\.service")
PROBE = 'for tool in uname python3 systemctl journalctl; do command -v "$tool" >/dev/null || printf "%s\\n" "$tool"; done'


def connection_error(stderr):
    detail = stderr.lower()
    if "could not resolve hostname" in detail or "name or service not known" in detail:
        return "SSH hostname could not be resolved. Check the host name and DNS."
    if any(text in detail for text in (
        "host key verification failed", "remote host identification has changed",
        "no host key is known", "offending", "strict checking",
    )):
        return "SSH host-key verification failed. Verify the host fingerprint and update the known-hosts credential."
    if any(text in detail for text in ("permission denied", "authentication failed", "no supported authentication", "load key")):
        return "SSH authentication failed. Check the username, private key, and authorized keys on the host."
    if any(text in detail for text in (
        "connection refused", "connection timed out", "no route to host",
        "network is unreachable", "connection closed", "connection reset",
    )):
        return "SSH transport failed. Check the host, port, network route, and SSH service."
    return "SSH command failed. Check the connection details and remote account permissions."


def probe(target):
    try:
        raw = run_command([*target, PROBE], classify_failure=connection_error)
    except OperationError as error:
        if error.status == 504:
            raise OperationError("SSH connection timed out. Check the host, port, and network route.", 504) from error
        raise
    missing = raw.decode(errors="replace").splitlines()
    tools = [name for name in ("uname", "python3", "systemctl", "journalctl") if name in missing]
    if tools:
        return {"message": "SSH connected. Optional host tools missing: " + ", ".join(tools) + "."}
    return {"message": "SSH connected. Host metrics and systemd tools are installed."}


def systemd_error(stderr):
    detail = stderr.lower()
    if "not found" in detail or "not been booted with systemd" in detail or "failed to connect to bus" in detail:
        return "Systemd is unavailable on this host. This view requires a running systemd service manager."
    if "permission denied" in detail or "insufficient permissions" in detail:
        return "The SSH account cannot read this systemd status or journal."
    return connection_error(stderr)


def validate(binding, schema):
    if binding.get("action") not in ("failed", "journal", "status"):
        raise ConfigError("Unknown SSH systemd action.")
    if binding["action"] != "failed" and schema.get("unit", {}).get("type") != "string":
        raise ConfigError("SSH systemd detail operations require a unit input.")


def execute(target, binding, inputs):
    action = binding["action"]
    if action != "failed" and not UNIT.fullmatch(inputs["unit"]):
        raise OperationError("Choose a valid service unit.")
    if action == "status":
        properties = {
            "ActiveState": "Active state", "SubState": "Service state",
            "Result": "Last result", "ExecMainCode": "Exit reason code",
            "ExecMainStatus": "Exit status", "ExecMainExitTimestamp": "Last exit",
        }
        command = ["systemctl", "show", "--property=" + ",".join(properties), "--", inputs["unit"]]
        raw = run_command([*target, shlex.join(command)], classify_failure=systemd_error)
        return {
            properties[key]: value for line in raw.decode(errors="replace").splitlines()
            for key, _, value in [line.partition("=")] if key in properties and value
        }
    if action == "journal":
        raw = run_command([
            *target, shlex.join(["journalctl", "--no-pager", "--lines=100", "--output=short-iso", "--unit=" + inputs["unit"]])
        ], classify_failure=systemd_error)
        return {"text": raw.decode(errors="replace")}
    raw = run_command([
        *target, "LC_ALL=C SYSTEMD_COLORS=0 systemctl list-units --type=service --state=failed --plain --no-legend --no-pager"
    ], classify_failure=systemd_error)
    rows = []
    for line in raw.decode(errors="replace").splitlines():
        fields = line.split(None, 4)
        if len(fields) >= 4 and fields[0].endswith(".service"):
            unit, load, active, state = fields[:4]
            rows.append({
                "unit": unit, "load": load, "active": active, "state": state,
                "description": fields[4] if len(fields) == 5 else "",
            })
    return rows
