"""Retire unused tunnels and reap expired integration jobs."""

import threading

from backend.ssh_transport import TunnelSpec, pool


class IntegrationLifecycle:
    def __init__(self, context, jobs):
        self.context, self.jobs = context, jobs
        self.cleanup_sockets = {}
        self.lock = threading.Lock()

    def ensure_cleanup(self, dashboard):
        desired = {}
        tunnels = set()
        if dashboard:
            for settings, target, provider, _ in dashboard.targets.values():
                if settings["connection"] == "http" and getattr(
                    target, "ssh_tunnel", None
                ):
                    tunnels.add(target.ssh_tunnel)
                if settings["connection"] != "docker_socket":
                    continue
                key = target.get("ssh_tunnel") or target["socket"]
                if isinstance(key, TunnelSpec):
                    tunnels.add(key)
                if provider == "docker_swarm" and settings.get("agent_image"):
                    desired[key] = target
        elif self.context.agent_image and not self.context.demo:
            desired[self.context.socket] = {"socket": self.context.socket}
        with self.lock:
            for key in self.cleanup_sockets.keys() - desired.keys():
                self.cleanup_sockets.pop(key).set()
            pool.retain(tunnels)
            for key in desired.keys() - self.cleanup_sockets.keys():
                stop = threading.Event()
                self.cleanup_sockets[key] = stop
                threading.Thread(
                    target=self.jobs.cleanup_workers,
                    args=(desired[key], stop),
                    daemon=True,
                ).start()
