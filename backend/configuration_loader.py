"""One system configuration assembled from one YAML file or a sorted YAML tree."""
import hashlib
from pathlib import Path

import yaml

from backend.configuration_types import UniqueKeys, mapping
from backend.errors import ConfigError

MAX_BYTES = 1024 * 1024
MAX_FILES = 256


def merge_config(previous, incoming):
    """Mappings merge recursively; a later scalar/list replaces the earlier value."""
    result = dict(previous)
    for key, value in incoming.items():
        if isinstance(result.get(key), dict) and isinstance(value, dict):
            result[key] = merge_config(result[key], value)
        else:
            result[key] = value
    return result


def configuration_snapshot(path):
    path = Path(path)
    try:
        directory = path.is_dir()
        if directory:
            paths = sorted((file for file in path.rglob('*')
                            if (file.is_file() or file.is_symlink()) and file.suffix.lower() in ('.yaml', '.yml') and
                            not any(part.startswith('.') for part in file.relative_to(path).parts)),
                           key=lambda file: file.relative_to(path).as_posix())
            if not paths:
                raise ConfigError(f'{path}: no YAML configuration files found.')
        else:
            paths = [path]
        if len(paths) > MAX_FILES:
            raise ConfigError(f'{path}: at most {MAX_FILES} configuration files are supported.')
        result, files, total = {}, [], 0
        digest = hashlib.sha256()
        root = path.resolve() if directory else path.parent.resolve()
        for file in paths:
            name = file.relative_to(path).as_posix() if directory else file.name
            if directory and not file.resolve().is_relative_to(root):
                raise ConfigError(f'{name}: configuration symlink resolves outside the config directory.')
            with file.open('rb') as source:
                raw = source.read(MAX_BYTES + 1)
            total += len(raw)
            if total > MAX_BYTES:
                raise ConfigError(f'{path}: combined configuration exceeds 1 MiB.')
            try:
                content = raw.decode('utf-8-sig')
                document = yaml.load(content, Loader=UniqueKeys)
                fragment = {} if document is None else mapping(document, name)
            except (ConfigError, UnicodeError, yaml.YAMLError) as error:
                raise ConfigError(f'{name}: {error}') from error
            result = merge_config(result, fragment)
            files.append({'path': name, 'yaml': content})
            # Include file boundaries and names: renames/deletions are revision changes.
            digest.update(len(name.encode()).to_bytes(4, 'big'))
            digest.update(name.encode())
            digest.update(len(raw).to_bytes(8, 'big'))
            digest.update(raw)
        # Preserve FileSettings' existing single-file revision contract.
        revision = digest.hexdigest() if directory else hashlib.sha256(raw).hexdigest()
        return {'config': result, 'files': files, 'revision': revision, 'directory': directory,
                'yaml': yaml.safe_dump(result, sort_keys=False) if directory else files[0]['yaml']}
    except ConfigError:
        raise
    except OSError as error:
        raise ConfigError(f'Could not load configuration {path}: {error}') from error
