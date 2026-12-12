"""Docker socket transport."""

import http.client
import json
import socket

from backend.api_support import ApiError
from backend.ssh_transport import docker_socket


class DockerConnection(http.client.HTTPConnection):
    def __init__(self, socket_path):
        super().__init__("localhost", timeout=15)
        self.socket_path = socket_path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


class DockerClient:
    def __init__(self, context):
        self.context = context

    def manager_socket(self):
        target = self.context.current_target.get()
        return docker_socket(target) if target is not None else self.context.socket

    def request(self, path, method="GET", body=None, *, binary=False, socket_path=None, headers=None):
        path_on_host = socket_path or self.manager_socket()
        conn = DockerConnection(path_on_host)
        try:
            payload = json.dumps(body).encode() if body is not None else None
            conn.request(
                method,
                path,
                payload,
                {**({"Content-Type": "application/json"} if payload else {}), **(headers or {})},
            )
            response = conn.getresponse()
            raw = response.read(10 * 1024 * 1024 + 1)
            if len(raw) > 10 * 1024 * 1024:
                raise ApiError("Docker response exceeded 10 MB.", 502)
            if response.status >= 400:
                try:
                    message = json.loads(raw).get("message", response.reason)
                except (ValueError, AttributeError):
                    message = response.reason
                raise ApiError(
                    message,
                    response.status if response.status in (400, 404, 409) else 502,
                )
            return raw if binary else json.loads(raw) if raw else None
        except FileNotFoundError as exc:
            raise ApiError(
                f"Docker socket not found at {path_on_host}. Check that the configured socket is mounted and visible to Declarack.",
                502,
            ) from exc
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise ApiError(f"Docker request failed: {exc}", 502) from exc
        finally:
            conn.close()

    def manager(self):
        if not self.context.demo and not self.request("/info").get("Swarm", {}).get(
            "ControlAvailable"
        ):
            raise ApiError("Connect Declarack to an active Swarm manager.", 409)

    def log_text(self, raw):
        if len(raw) >= 8 and raw[0] in (0, 1, 2) and raw[1:4] == b"\0\0\0":
            frames, offset = [], 0
            while offset + 8 <= len(raw):
                end = offset + 8 + int.from_bytes(raw[offset + 4 : offset + 8], "big")
                if end > len(raw):
                    break
                frames.append(raw[offset + 8 : end])
                offset = end
            raw = b"".join(frames)
        return raw.decode(errors="replace")
