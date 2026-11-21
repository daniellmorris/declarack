"""Docker/Swarm names, paths and bounded text inputs."""

import re
from pathlib import Path

from backend.api_support import ApiError

COMPOSE_MAX = 512 * 1024
ARCHIVE_MAX = 16 * 1024 * 1024
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
RESOURCE_ID = re.compile(r"[a-z0-9]{12,64}")
AGENT_LABEL = "io.declarack.worker-job"
AGENT_TTL = "io.declarack.worker-job.expires"


def valid_name(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ApiError(
            "Use a name of up to 64 letters, numbers, dots, underscores, or hyphens."
        )
    return value


def text_field(body, key, limit=512):
    value = body.get(key, "")
    if not isinstance(value, str) or len(value.encode()) > limit or "\x00" in value:
        raise ApiError(f"Invalid {key}.")
    return value


def relative(value):
    path = Path(value)
    if not value or path.is_absolute() or ".." in path.parts or "\\" in value:
        raise ApiError("Use a relative path without parent directory references.")
    return path


def within(root, child):
    path = (root / child).resolve()
    if not path.is_relative_to(root):
        raise ApiError("The path must stay within the configured stack directory.")
    return path
