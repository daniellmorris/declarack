"""Deployment settings and request-local target context for Docker integrations."""

import os
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from backend.compatibility import setting


class DockerContext:
    def __init__(self):
        self.demo = setting("DECLARACK_MODE") == "demo"
        self.socket = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")
        self.legacy_target = None
        self.stack_root = Path(setting("DECLARACK_STACK_ROOT", "/stacks")).resolve()
        self.demo_directory = tempfile.TemporaryDirectory() if self.demo else None
        self.data = Path(
            self.demo_directory.name
            if self.demo
            else setting("DECLARACK_DATA", "/data")
        )
        self.agent_image = setting("DECLARACK_AGENT_IMAGE", "")
        self.host_metrics = setting("DECLARACK_HOST_METRICS") == "1"
        self.metrics_disk_path = setting("DECLARACK_HOST_DISK_PATH", "/etc")
        self.worker_socket = setting("DECLARACK_WORKER_SOCKET", "/var/run/docker.sock")
        self.current_target = ContextVar("docker_target", default=None)

    @contextmanager
    def use_target(self, target):
        token = self.current_target.set(target)
        try:
            yield
        finally:
            self.current_target.reset(token)
