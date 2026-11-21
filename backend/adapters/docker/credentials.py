"""Target-scoped registry authentication with short-lived Docker CLI config."""

import base64
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from backend.configuration_types import absolute, mapping, read_credential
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
    registries = mapping(target.get("registry_credentials", {}), "registry_credentials")
    normalized = {}
    for host, profile in registries.items():
        host = registry_host(host)
        profile = mapping(profile, "registry credential")
        if (
            not isinstance(profile.get("username"), str)
            or not profile["username"]
            or any(char in profile["username"] for char in ":\r\n\0")
        ):
            raise ConfigError("Registry credentials require a username.")
        absolute(profile.get("password_file"), "Registry password file")
        if host in normalized:
            raise ConfigError("Duplicate registry credential hostname.")
        normalized[host] = dict(profile)
    target["registry_credentials"] = normalized
    profiles = mapping(target.get("git_credentials", {}), "git_credentials")
    for name, profile in profiles.items():
        profile = mapping(profile, "Git credential")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name):
            raise ConfigError("Git credential IDs must be simple names.")
        host = profile.get("host")
        if (
            not isinstance(host, str)
            or not host
            or urlsplit("https://" + host).netloc != host
            or any(char in host for char in "/@?#\\\r\n")
        ):
            raise ConfigError("Git credentials require a hostname and optional port.")
        if "identity_file" in profile:
            if "token_file" in profile:
                raise ConfigError(
                    "Choose SSH identity or HTTPS token for a Git credential."
                )
            absolute(profile["identity_file"], "Git SSH identity file")
            absolute(profile.get("known_hosts_file"), "Git known hosts file")
        else:
            absolute(profile.get("token_file"), "Git token file")
            if (
                not isinstance(profile.get("username"), str)
                or not profile["username"]
                or any(c in profile["username"] for c in "\r\n\0")
            ):
                raise ConfigError("Git HTTPS credentials require a username.")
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
        password = read_credential(profile["password_file"])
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
def docker_config(target):
    profiles = (target or {}).get("registry_credentials") or {}
    if not profiles:
        yield "/etc/declarack/docker"
        return
    with tempfile.TemporaryDirectory(prefix="declarack-registry-") as directory:
        auths = {}
        for host, profile in profiles.items():
            try:
                password = read_credential(profile["password_file"])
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
        yield directory
