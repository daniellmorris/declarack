"""Target-scoped registry authentication with short-lived Docker CLI config."""

import base64
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from backend.configuration_types import mapping
from backend.credentials import read_secret
from backend.errors import ConfigError, OperationError


def registry_host(value):
    if not isinstance(value, str):
        raise ConfigError("Registry names must be hostnames, optionally with a port.")
    value = value.lower()
    if value in ("docker.io", "index.docker.io", "https://index.docker.io/v1/"):
        return "https://index.docker.io/v1/"
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*(?::[0-9]{1,5})?", value):
        raise ConfigError(
            "Use a registry hostname and optional port, without a URL path."
        )
    return value.lower()


def prepare_credentials(target):
    from backend.credentials import catalog

    credentials = catalog(target)
    normalized = {}
    for host, identifier in mapping(
        target.get("registry_credentials", {}), "registry_credentials"
    ).items():
        host = registry_host(host)
        profile = credentials.get(identifier, "basic")
        if ":" in profile["username"]:
            raise ConfigError("Registry username cannot contain a colon.")
        if profile.get("host") and registry_host(profile["host"]) != host:
            raise ConfigError("Registry credential host does not match.")
        if host in normalized:
            raise ConfigError("Duplicate registry credential hostname.")
        normalized[host] = {
            "username": profile["username"],
            "password_source": profile["password"],
        }
    target["registry_credentials"] = normalized
    references = target.get("git_credentials", [])
    if not isinstance(references, list) or len(references) != len(
        set(item for item in references if isinstance(item, str))
    ):
        raise ConfigError("git_credentials must list unique named credential IDs.")
    profiles = {}
    for identifier in references:
        profile = credentials.get(identifier, ("basic", "ssh"))
        host = profile.get("host")
        if (
            not isinstance(host, str)
            or not host
            or urlsplit("https://" + host).netloc != host
            or any(c in host for c in "/@?#\\\r\n")
        ):
            raise ConfigError(
                "Git credential profiles require a host and optional port."
            )
        if profile["type"] == "ssh":
            profiles[identifier] = {"host": host, **credentials.ssh(identifier)}
        else:
            profiles[identifier] = {
                "host": host,
                "username": profile["username"],
                "token_source": profile["password"],
            }
    target["git_credentials"] = profiles
    return target


def registry_auth(target, image):
    first = image.split("/", 1)[0]
    host = (
        first
        if "/" in image and ("." in first or ":" in first or first == "localhost")
        else "docker.io"
    )
    try:
        host = registry_host(host)
    except ConfigError:
        return None
    profile = (target.get("registry_credentials") or {}).get(host)
    if not profile:
        return None
    try:
        password = read_secret(profile["password_source"])
    except (ConfigError, OSError) as error:
        raise OperationError(
            "Could not read the configured registry credential file.", 409
        ) from error
    return base64.urlsafe_b64encode(
        json.dumps(
            {
                "username": profile["username"],
                "password": password,
                "serveraddress": registry_host(host),
            }
        ).encode()
    ).decode()


@contextmanager
def docker_config(target, *, compose=False):
    profiles = (target or {}).get("registry_credentials") or {}
    if not profiles:
        yield "/etc/declarack/docker"
        return
    with tempfile.TemporaryDirectory(prefix="declarack-registry-") as directory:
        auths = {}
        for host, profile in profiles.items():
            try:
                password = read_secret(profile["password_source"])
            except (ConfigError, OSError) as error:
                raise OperationError(
                    "Could not read a configured registry credential file.", 409
                ) from error
            auths[host] = {
                "auth": base64.b64encode(
                    (profile["username"] + ":" + password).encode()
                ).decode()
            }
        path = Path(directory) / "config.json"
        with open(
            path, "w", opener=lambda name, flags: os.open(name, flags, 0o600)
        ) as stream:
            json.dump({"auths": auths}, stream)
        if compose:
            # Retain the CLI's user-installed Compose plugin without copying its
            # global credentials, contexts, or credential-helper configuration.
            config_root = Path(os.environ.get("DOCKER_CONFIG") or Path.home() / ".docker")
            plugin = config_root / "cli-plugins" / "docker-compose"
            if plugin.is_file() and os.access(plugin, os.X_OK):
                plugin_directory = Path(directory) / "cli-plugins"
                plugin_directory.mkdir()
                (plugin_directory / "docker-compose").symlink_to(plugin.resolve())
        yield directory
