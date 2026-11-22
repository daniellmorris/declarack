"""OpenSSH command arguments and supervised stream-local forwarding."""

import atexit
import re
import subprocess
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from time import monotonic

from backend.configuration_types import absolute
from backend.credentials import catalog
from backend.errors import ConfigError, OperationError


def ssh_arguments(settings):
    if any(key in settings for key in ('identity_file','known_hosts_file','user')):
        raise ConfigError('SSH connections use credential: <profile-id>; move usernames and key files into credentials.')
    credential = catalog(settings).ssh(settings.get('credential'))
    host, user = settings.get("host"), credential['user']
    if not isinstance(host, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.:-]*", host):
        raise ConfigError("SSH target requires a valid host.")
    if not isinstance(user, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", user):
        raise ConfigError("SSH target requires a valid user.")
    port = settings.get("port", 22)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ConfigError("SSH port must be between 1 and 65535.")
    if not catalog(settings).allows_host(settings['credential'],host,port):
        raise ConfigError('SSH credential host does not match this target.')
    identity = absolute(credential.get("identity_file"), "SSH identity file")
    hosts = absolute(credential.get("known_hosts_file"), "SSH known hosts file")
    if not Path(identity).is_file() or not Path(hosts).is_file():
        raise ConfigError("SSH identity and known hosts must be mounted files.")
    return ["ssh", "-F", "/dev/null", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=5", "-o", "GlobalKnownHostsFile=/dev/null",
            "-o", "UserKnownHostsFile=" + hosts, "-i", identity, "-p", str(port), "-l", user, "--", host]


@dataclass(frozen=True)
class TunnelSpec:
    args: tuple
    remote_socket: str

    @classmethod
    def from_settings(cls, settings):
        if not isinstance(settings, dict):
            raise ConfigError("ssh_tunnel must be a mapping.")
        remote_socket = absolute(settings.get("remote_socket", "/var/run/docker.sock"), "Remote Docker socket")
        if any(character in remote_socket for character in ":\0\r\n") or len(remote_socket.encode()) > 100:
            raise ConfigError("Invalid remote Docker socket path.")
        return cls(tuple(ssh_arguments(settings)), remote_socket)

    def command(self, local_socket):
        return [*self.args[:-2], "-N", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15",
                "-o", "ServerAliveCountMax=3", "-o", "StreamLocalBindUnlink=yes",
                "-L", f"{local_socket}:{self.remote_socket}", *self.args[-2:]]


@dataclass(frozen=True)
class TCPTunnelSpec:
    args: tuple
    remote_host: str
    remote_port: int

    @classmethod
    def from_settings(cls, settings, *, remote_host, remote_port):
        if not isinstance(settings, dict):
            raise ConfigError("ssh_tunnel must be a mapping.")
        host = settings.get("remote_host", remote_host)
        port = settings.get("remote_port", remote_port)
        if not isinstance(host, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.:-]*", host):
            raise ConfigError("Invalid tunnel destination host.")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ConfigError("Tunnel destination port must be between 1 and 65535.")
        return cls(tuple(ssh_arguments(settings)), host, port)

    def command(self, local_socket):
        host = f"[{self.remote_host}]" if ":" in self.remote_host else self.remote_host
        return [*self.args[:-2], "-N", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15",
                "-o", "ServerAliveCountMax=3", "-o", "StreamLocalBindUnlink=yes",
                "-L", f"{local_socket}:{host}:{self.remote_port}", *self.args[-2:]]


class Tunnel:
    def __init__(self, spec):
        self.directory = TemporaryDirectory(prefix="declarack-ssh-", dir="/tmp")
        self.path = Path(self.directory.name) / "docker.sock"
        self.stop = Event()
        self.ready = Event()
        self.process = None
        self.thread = Thread(target=self.supervise, args=(spec,), daemon=True)
        self.thread.start()

    def socket(self):
        deadline = monotonic() + 7
        while not self.stop.is_set() and monotonic() < deadline:
            if self.ready.wait(0.15) and self.process and self.process.poll() is None and self.path.is_socket():
                return str(self.path)
        raise OperationError("The SSH tunnel is unavailable. Check the SSH connection and host key, then retry.", 502)

    def supervise(self, spec):
        delay = 1
        while not self.stop.is_set():
            self.path.unlink(missing_ok=True)
            self.ready.clear()
            try:
                self.process = subprocess.Popen(spec.command(self.path), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
            except OSError:
                self.stop.wait(delay)
                delay = min(30, delay * 2)
                continue
            started = monotonic()
            try:
                while self.process.poll() is None and not self.stop.is_set():
                    if self.path.is_socket():
                        self.ready.set()
                    self.stop.wait(0.15)
            finally:
                self.ready.clear()
                if self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait()
                self.path.unlink(missing_ok=True)
            if monotonic() - started >= 30:
                delay = 1
            self.stop.wait(delay)
            delay = min(30, delay * 2)

    def close(self):
        self.stop.set()
        self.thread.join()
        self.directory.cleanup()


class TunnelPool:
    def __init__(self):
        self.active = {}
        self.allowed = None
        self.lock = Lock()

    def socket(self, spec):
        with self.lock:
            if self.allowed is not None and spec not in self.allowed:
                raise OperationError("The target connection changed. Reload the dashboard and retry.", 409)
            if spec not in self.active:
                self.active[spec] = Tunnel(spec)
            tunnel = self.active[spec]
        return tunnel.socket()

    def retain(self, desired):
        with self.lock:
            self.allowed = set(desired)
            obsolete = [self.active.pop(spec) for spec in self.active.keys() - self.allowed]
        for tunnel in obsolete:
            tunnel.close()

    def close(self):
        self.retain(set())


pool = TunnelPool()
current_pool = ContextVar("docker_ssh_tunnel_pool", default=pool)
atexit.register(pool.close)


@contextmanager
def isolated_tunnels():
    temporary = TunnelPool()
    token = current_pool.set(temporary)
    try:
        yield
    finally:
        current_pool.reset(token)
        temporary.close()


def docker_socket(target):
    tunnel = target.get("ssh_tunnel")
    return current_pool.get().socket(tunnel) if tunnel else target["socket"]
