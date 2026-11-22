"""Named credential profiles shared by connections, adapters and setup forms."""

import atexit
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.parse import urlsplit

from backend.configuration_types import absolute, mapping, named, read_credential
from backend.errors import ConfigError

_CACHE = None
_LOCK = Lock()


def materialize(text):
    """Private process-lifetime files for tools such as OpenSSH; never authoritative."""
    global _CACHE
    with _LOCK:
        if _CACHE is None:
            _CACHE = TemporaryDirectory(prefix="declarack-credentials-")
            atexit.register(_CACHE.cleanup)
        path = Path(_CACHE.name) / hashlib.sha256(text.encode()).hexdigest()
        if not path.exists():
            with open(
                path, "w", opener=lambda name, flags: os.open(name, flags, 0o600)
            ) as stream:
                stream.write(text)
        return str(path)


def read_secret(value):
    return read_credential(value["file"]) if "file" in value else value["value"]


class Credentials:
    def __init__(self, definitions=None):
        self.definitions = mapping(
            {} if definitions is None else definitions, "credentials"
        )
        for identifier, profile in self.definitions.items():
            named(identifier, "credentials")
            profile = mapping(profile, identifier)
            kind = profile.get("type")
            if not isinstance(kind, str):
                raise ConfigError(f"{identifier}: credential type must be text.")
            fields = {
                "token": {"token"},
                "basic": {"username", "password"},
                "ssh": {"username", "private_key", "known_hosts"},
            }.get(kind)
            if fields is None or set(profile) - (fields | {"type", "label", "host"}):
                raise ConfigError(
                    f"{identifier}: choose token, basic or ssh and their credential fields."
                )
            for key in ("label", "host", "username"):
                if key in profile and (
                    not isinstance(profile[key], str)
                    or not profile[key]
                    or any(c in profile[key] for c in "\r\n\0")
                ):
                    raise ConfigError(f"{identifier}: invalid {key}.")
            if profile.get("host"):
                host = profile["host"]
                try:
                    parsed = urlsplit("https://" + host)
                    valid = (
                        bool(parsed.hostname)
                        and parsed.netloc == host
                        and not parsed.username
                        and not parsed.path
                        and not parsed.query
                        and not parsed.fragment
                        and not any(c.isspace() for c in host)
                        and (parsed.port is None or 1 <= parsed.port <= 65535)
                    )
                except ValueError:
                    valid = False
                if not valid:
                    raise ConfigError(
                        f"{identifier}: host must be a hostname and optional port."
                    )
            if kind in ("basic", "ssh") and not profile.get("username"):
                raise ConfigError(f"{identifier}: username is required.")
            for field in fields - {"username"}:
                secret = mapping(profile.get(field), identifier + "." + field)
                if set(secret) not in ({"file"}, {"value"}):
                    raise ConfigError(
                        f"{identifier}.{field}: choose exactly one file or value."
                    )
                if "file" in secret:
                    absolute(secret["file"], identifier + "." + field)
                elif (
                    not isinstance(secret["value"], str)
                    or not secret["value"]
                    or len(secret["value"].encode()) > 65536
                    or "\0" in secret["value"]
                ):
                    raise ConfigError(
                        f"{identifier}.{field}: provide nonempty text under 64 KiB."
                    )

    def get(self, identifier, kind=None):
        if not isinstance(identifier, str) or identifier not in self.definitions:
            raise ConfigError("Select a configured credential profile.")
        profile = self.definitions[identifier]
        if kind and profile["type"] not in ((kind,) if isinstance(kind, str) else kind):
            raise ConfigError(
                f"{identifier}: credential type is incompatible with this connection."
            )
        return profile

    def allows_host(self, identifier, host, port):
        restriction = self.get(identifier).get("host")
        if not restriction:
            return True
        parsed = urlsplit("https://" + restriction)
        return parsed.hostname.lower() == host.lower() and (
            parsed.port is None or parsed.port == port
        )

    def secret(self, identifier, field):
        return read_secret(self.get(identifier)[field])

    def file(self, identifier, field):
        value = self.get(identifier)[field]
        if "file" in value:
            return value["file"]
        text = value["value"]
        if field in ("private_key", "known_hosts") and not text.endswith("\n"):
            text += "\n"
        return materialize(text)

    def ssh(self, identifier):
        profile = self.get(identifier, "ssh")
        return {
            "user": profile["username"],
            "identity_file": self.file(identifier, "private_key"),
            "known_hosts_file": self.file(identifier, "known_hosts"),
        }


def catalog(settings):
    return settings.get("_credentials") or Credentials()
