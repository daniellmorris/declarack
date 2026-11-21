"""YAML loading and common deployment configuration values."""

import re
from pathlib import Path

import yaml

from backend.errors import ConfigError

ID = re.compile(r"[a-z][a-z0-9_.-]{0,79}")


class UniqueKeys(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = set()
        for key, _ in node.value:
            value = self.construct_object(key, deep=deep)
            if (
                not isinstance(value, (str, int, float, bool, type(None)))
                or value in keys
            ):
                raise ConfigError(
                    f"Invalid or duplicate YAML key at line {key.start_mark.line + 1}."
                )
            keys.add(value)
        return super().construct_mapping(node, deep=deep)


def mapping(value, context):
    if not isinstance(value, dict):
        raise ConfigError(f"{context} must be a mapping.")
    return value


def load_yaml(path):
    try:
        if path.stat().st_size > 1024 * 1024:
            raise ConfigError(f"{path}: YAML exceeds 1 MiB.")
        return mapping(yaml.load(path.read_text(), Loader=UniqueKeys), str(path))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"Could not load {path}: {exc}") from exc


def package_path(root, name):
    if not isinstance(name, str) or not name:
        raise ConfigError(f"{root}: expected a package-relative file.")
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ConfigError(f"{root}: invalid package file {name}.")
    return path


def named(name, context):
    if not isinstance(name, str) or not ID.fullmatch(name):
        raise ConfigError(f"{context}: invalid identifier {name!r}.")
    return name


def absolute(value, label):
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ConfigError(f"{label} must be an absolute path.")
    return value


def read_credential(path):
    try:
        value = Path(absolute(path, "Credential file")).read_text().rstrip("\r\n")
    except (OSError, ValueError) as exc:
        raise ConfigError("Could not read configured credential file.") from exc
    if not value or any(character in value for character in "\r\n\0"):
        raise ConfigError("Credential file must contain a single nonempty value.")
    return value
