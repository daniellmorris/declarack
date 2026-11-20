"""Upgrade compatibility for installations predating the Declarack name.

New deployments use Declarack names. Legacy identifiers are confined here so an
upgrade can reuse environment settings and existing stack data without copying or
renaming an active SQLite database.
"""
import os
from pathlib import Path

LEGACY_PREFIX = "SWARMDECK_"
LEGACY_DATABASE = "swarmdeck.sqlite"
LEGACY_WORKER_LABEL = "io.swarmdeck.worker-job"
LEGACY_ACTION_HEADER = "X-SwarmDeck-Action"


def setting(name, default=None):
    if name in os.environ:
        return os.environ[name]
    if name.startswith("DECLARACK_"):
        return os.environ.get(LEGACY_PREFIX + name.removeprefix("DECLARACK_"), default)
    return os.environ.get(name, default)


def database_path(directory):
    directory = Path(directory)
    current = directory / "declarack.sqlite"
    legacy = directory / LEGACY_DATABASE
    return legacy if not current.exists() and legacy.exists() else current


def is_worker(labels):
    return any((labels or {}).get(key) == "1" for key in ("io.declarack.worker-job", LEGACY_WORKER_LABEL))


def worker_expiry(labels):
    return labels.get("io.declarack.worker-job.expires", labels.get(LEGACY_WORKER_LABEL + ".expires", ""))
