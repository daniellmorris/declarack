"""Adapter discovery, dependency resolution and connection/executor registration."""

import sys
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
from types import MappingProxyType

from backend.configuration_types import load_yaml, mapping, named, package_path
from backend.errors import ConfigError


@dataclass(frozen=True)
class Connector:
    prepare: object
    describe: object
    probe: object = None
    bind: object = None


@dataclass(frozen=True)
class Executor:
    connection: str
    validate: object
    execute: object


class Registry:
    def __init__(self):
        self.notification_providers = {}
        self.connectors = {}
        self.executors = {}
        self.operations = {}
        self.views = {}
        self.pages = {}
        self.integration_templates = {}
        self.role_templates = {}
        self.configuration_forms = {}

    @staticmethod
    def add(store, name, value):
        named(name, "Registry")
        if name in store:
            raise ConfigError(f"Duplicate registry identifier {name}.")
        store[name] = value

    def connection(self, name, prepare, describe, probe=None, bind=None):
        self.add(self.connectors, name, Connector(prepare, describe, probe, bind))

    def executor(self, name, connection, validate, execute):
        self.add(self.executors, name, Executor(connection, validate, execute))


def discover(roots, services):
    packages = {}
    registry = Registry()
    for root in roots:
        if not root.exists():
            continue
        for path in sorted(root.glob("*/adapter.yaml")):
            manifest = load_yaml(path)
            if 'features' in manifest:
                raise ConfigError(f'{path}: register views and pages, not features.')
            adapter_id = named(manifest.get("id"), str(path))
            if (
                type(manifest.get("api_version")) is not int
                or manifest["api_version"] != 1
            ):
                raise ConfigError(f"{path}: unsupported adapter API version.")
            registry.add(packages, adapter_id, (path.parent, manifest))

    loading, loaded = set(), set()

    def register(adapter_id):
        if adapter_id in loaded:
            return
        if adapter_id in loading or adapter_id not in packages:
            raise ConfigError(f"Missing or cyclic adapter dependency: {adapter_id}.")
        loading.add(adapter_id)
        root, manifest = packages[adapter_id]
        dependencies = manifest.get("depends_on", [])
        if not isinstance(dependencies, list):
            raise ConfigError(f"{adapter_id}: depends_on must be a list.")
        for dependency in dependencies:
            register(named(dependency, adapter_id))
        entrypoint = manifest.get("entrypoint", "")
        if not isinstance(entrypoint, str) or ":" not in entrypoint:
            raise ConfigError(f"{adapter_id}: expected file:function entrypoint.")
        file, function = entrypoint.rsplit(":", 1)
        path = package_path(root, file)
        module_name = "_declarack_adapter_" + adapter_id.encode().hex()
        spec = spec_from_file_location(
            module_name, path, submodule_search_locations=[str(root)]
        )
        if not spec or not spec.loader:
            raise ConfigError(f"{adapter_id}: cannot import {file}.")
        module = module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
            getattr(module, function)(registry, MappingProxyType(services))
        except Exception as exc:
            sys.modules.pop(module_name, None)
            raise ConfigError(f"{adapter_id}: {exc}") from exc
        for kind in (
            "operations",
            "views",
            "pages",
            "integration_templates",
            "role_templates",
            "configuration_forms",
        ):
            files = manifest.get(kind, [])
            if not isinstance(files, list):
                raise ConfigError(f"{adapter_id}: {kind} must be a list of files.")
            for file in files:
                document = load_yaml(package_path(root, file))
                for name, definition in mapping(document.get(kind), str(file)).items():
                    registry.add(
                        getattr(registry, kind), name, mapping(definition, name)
                    )
        loading.remove(adapter_id)
        loaded.add(adapter_id)

    for adapter_id in packages:
        register(adapter_id)
    from backend.configuration.role_templates import validate

    for name, definition in registry.role_templates.items():
        validate(definition, name)
        if any(op not in registry.operations for op in definition["operations"]):
            raise ConfigError(f"{name}: unknown role-template operation.")
    return registry
