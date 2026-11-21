"""Discovery and dispatch for deployment-managed dashboard definitions."""

from dataclasses import dataclass
from copy import deepcopy
from contextvars import ContextVar
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re
import sys
from types import MappingProxyType

import yaml

ID = re.compile(r"[a-z][a-z0-9_.-]{0,79}")


CURRENT_TARGET = ContextVar("declarack_current_target", default=None)


class ConfigError(ValueError):
    pass


class OperationError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class UniqueKeys(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = set()
        for key, _ in node.value:
            value = self.construct_object(key, deep=deep)
            if not isinstance(value, (str, int, float, bool, type(None))) or value in keys:
                raise ConfigError(f"Invalid or duplicate YAML key at line {key.start_mark.line + 1}.")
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
        self.connectors = {}
        self.executors = {}
        self.operations = {}
        self.features = {}
        self.integration_templates = {}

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
            adapter_id = named(manifest.get("id"), str(path))
            if type(manifest.get("api_version")) is not int or manifest["api_version"] != 1:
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
        spec = spec_from_file_location(module_name, path, submodule_search_locations=[str(root)])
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
        for kind in ("operations", "features", "integration_templates"):
            files = manifest.get(kind, [])
            if not isinstance(files, list):
                raise ConfigError(f"{adapter_id}: {kind} must be a list of files.")
            for file in files:
                document = load_yaml(package_path(root, file))
                for name, definition in mapping(document.get(kind), str(file)).items():
                    registry.add(getattr(registry, kind), name, mapping(definition, name))
        loading.remove(adapter_id)
        loaded.add(adapter_id)

    for adapter_id in packages:
        register(adapter_id)
    return registry


def arguments(schema, supplied):
    if not isinstance(supplied, dict) or set(supplied) - schema.keys():
        raise OperationError("Provide only the declared input fields.")
    result = {}
    supplied = {**{name: deepcopy(field["default"]) for name, field in schema.items() if "default" in field}, **supplied}
    for name, field in schema.items():
        if name not in supplied:
            if field.get("required", True):
                raise OperationError(f"Missing input {name}.")
            continue
        value = supplied[name]
        kind = field["type"]
        if kind == "integer":
            valid = type(value) is int and field.get("min", 0) <= value <= field.get("max", 1000)
        elif kind == "boolean":
            valid = type(value) is bool
        elif kind == "text":
            valid = isinstance(value, str) and len(value.encode()) <= 700 * 1024 and "\0" not in value
        elif kind == "list":
            valid = isinstance(value, list) and len(value) <= field.get("max_items", 20)
        elif kind == "object":
            try:
                valid = isinstance(value, dict) and len(json.dumps(value, allow_nan=False).encode()) <= 700 * 1024
            except (ValueError, TypeError):
                valid = False
        else:
            valid = isinstance(value, str) and len(value) <= 512 and "\0" not in value
            if valid and kind == "choice":
                valid = value in field["choices"]
            if valid and 'pattern' in field:
                valid = re.fullmatch(field['pattern'], value) is not None
            if valid:
                valid = len(value) >= field.get('min_length', 0) and len(value) <= field.get('max_length', 512)
        if not valid:
            raise OperationError(f"Invalid input {name}.")
        result[name] = value
    return result


def input_schema(fields, context):
    for name, field in mapping(fields, context).items():
        named(name, context)
        field = mapping(field, name)
        kind = field.get("type")
        if kind not in ("string", "integer", "boolean", "choice", "text", "list", "object"):
            raise ConfigError(f"{context}: unsupported input type for {name}.")
        if 'pattern' in field:
            if kind != 'string' or not isinstance(field['pattern'], str) or len(field['pattern']) > 256:
                raise ConfigError(f'{context}: invalid string pattern.')
            try: re.compile(field['pattern'])
            except re.error as error: raise ConfigError(f'{context}: invalid string pattern.') from error
        for key in ('min_length', 'max_length'):
            if key in field and (kind not in ('string', 'choice') or type(field[key]) is not int or not 0 <= field[key] <= 512):
                raise ConfigError(f'{context}: invalid string length constraint.')
        if field.get('min_length', 0) > field.get('max_length', 512): raise ConfigError(f'{context}: reversed string length constraints.')
        if "max_items" in field and (kind != "list" or type(field["max_items"]) is not int or not 1 <= field["max_items"] <= 1000):
            raise ConfigError(f'{context}: invalid list max_items.')
        if "default" in field:
            try: arguments({name: {key:value for key,value in field.items() if key != "default"}}, {name:field["default"]})
            except (OperationError, TypeError, ValueError) as error: raise ConfigError(f'{context}: invalid input default: {error}') from error
        if kind == "choice":
            choices = field.get("choices")
            if not isinstance(choices, list) or not choices or not all(isinstance(value, str) for value in choices):
                raise ConfigError(f"{context}: {name} requires a list of choices.")
        if kind == "integer" and (type(field.get("min", 0)) is not int or type(field.get("max", 1000)) is not int
                                  or field.get("min", 0) > field.get("max", 1000)):
            raise ConfigError(f"{context}: invalid integer bounds for {name}.")
    return fields


def define_fields(fields, feature):
    if not isinstance(fields, list) or any(not isinstance(field, dict) or
            not all(isinstance(field.get(key), str) for key in ("label", "value")) for field in fields):
        raise ConfigError(f"{feature}: columns and fields require labels and JSONata expressions.")


def related_operations(feature):
    operations = []
    def visit(definition):
        if not isinstance(definition, dict):
            return
        if definition.get("operation"):
            operations.append(definition["operation"])
        visit(definition.get("children"))
        for section in definition.get("sections", []):
            visit(section)
    visit(feature.get("children"))
    visit(feature.get("related"))
    return operations


class Dashboard:
    def __init__(self, config, registry):
        self.registry = registry
        self.operations = dict(registry.operations)
        self.features = dict(registry.features)
        self.integration_templates = dict(registry.integration_templates)
        self.targets = {}
        for kind in ("operations", "features", "integration_templates"):
            store = getattr(self, kind)
            for name, definition in mapping(config.get(kind, {}), kind).items():
                registry.add(store, name, mapping(definition, name))
        from backend.integration_templates import validate as validate_template
        for name, definition in self.integration_templates.items():validate_template(definition,name)
        for name, operation in self.operations.items():
            bindings = mapping(operation.get("bindings"), name)
            if not bindings:
                raise ConfigError(f"{name}: define at least one binding.")
            for target_type, binding in bindings.items():
                target_type = named(target_type, name)
                binding = mapping(binding, name)
                executor = registry.executors.get(binding.get("executor"))
                if executor is None:
                    raise ConfigError(f"{name}: unknown executor {binding.get('executor')}.")
                schema = input_schema(binding.get("inputs", {}), name)
                executor.validate(binding, schema)
        for name, feature in self.features.items():
            if not isinstance(feature.get("title"), str):
                raise ConfigError(f"{name}: expected a title.")
            actions = feature.get("actions", [])
            if not isinstance(actions, list):
                raise ConfigError(f"{name}: expected a list of actions.")
            workflow = mapping(feature.get("workflow", {}), name)
            variants=mapping(feature.get('workflow_by_provider',{}),name)
            for provider,variant in variants.items():
                if not isinstance(provider,str):raise ConfigError(f'{name}: invalid workflow provider.')
                mapping(variant,name)
            all_workflows=[workflow,*variants.values()]
            if any(not isinstance(definition.get("actions",[]),list) for definition in all_workflows):raise ConfigError(f"{name}: workflow actions must be lists.")
            workflow_actions = [action for definition in all_workflows for action in definition.get("actions", [])]
            if not isinstance(workflow_actions, list):
                raise ConfigError(f"{name}: workflow actions must be a list.")
            from backend.workflow_schema import validate_workflow
            for definition in all_workflows:validate_workflow(definition, name)
            from backend.form_options import validate_sources
            option_sources=validate_sources(all_workflows,self.features,self.operations,name)
            references = [*option_sources,feature.get("operation"), *(mapping(action, name).get("operation") for action in workflow_actions), *(mapping(action, name).get("operation") for action in actions)]
            if "selector" in feature:
                references.append(mapping(feature["selector"], name).get("operation"))
            if "details" in feature:
                references.append(mapping(feature["details"], name).get("operation"))
            references.extend(related_operations(feature))
            for reference in references:
                if not isinstance(reference, str) or reference not in self.operations:
                    raise ConfigError(f"{name}: unknown operation {reference!r}.")
            if "environment" in feature:
                summary = mapping(feature["environment"], name)
                define_fields(summary.get("cards"), name + " environment cards")
                if not summary.get("cards"):
                    raise ConfigError(f"{name}: environment cards must not be empty.")
                operation = self.operations[feature["operation"]]
                if feature.get("manual") or operation.get("on_demand"):
                    raise ConfigError(f"{name}: environment summaries cannot run on-demand operations.")
                if any(binding.get("inputs") for binding in operation["bindings"].values()):
                    raise ConfigError(f"{name}: environment summaries require an operation without inputs.")
            from backend.view_schema import feature_settings
            feature_settings(feature,name)
            from backend.view_schema import capabilities
            capabilities(feature,self.operations,name)
            columns = feature.get("columns", [])
            define_fields(columns, name)
            if "details" in feature:
                details = feature["details"]
                define_fields(details.get("fields"), name)
                if self.operations[details["operation"]].get("on_demand"):
                    raise ConfigError(f"{name}: on-demand operations cannot load automatically in detail views.")
        for name, settings in mapping(config.get("targets"), "targets").items():
            named(name, "targets")
            settings = mapping(settings, name)
            connector = registry.connectors.get(settings.get("connection"))
            if connector is None:
                raise ConfigError(f"{name}: unknown connection {settings.get('connection')}.")
            state = connector.prepare(settings)
            provider = connector.describe(state)
            features = settings.get("features", [])
            if not isinstance(features, list):
                raise ConfigError(f"{name}: features must be a list.")
            if connector.bind is not None:
                state = connector.bind(state, name, config)
            available = {key: definition["bindings"][provider] for key, definition in self.operations.items()
                         if provider in definition["bindings"]}
            for operation, binding in available.items():
                if registry.executors[binding["executor"]].connection != settings["connection"]:
                    raise ConfigError(f"{name}: {operation} uses an incompatible executor.")
            for feature in features:
                if not isinstance(feature, str) or feature not in self.features:
                    raise ConfigError(f"{name}: unknown feature {feature!r}.")
                definition = self.features[feature]
                if definition["operation"] not in available:
                    raise ConfigError(f"{name}: feature {feature} has no compatible operation.")
                detail_operation = definition.get("details", {}).get("operation")
                if detail_operation and detail_operation not in available:
                    raise ConfigError(f"{name}: feature {feature} has no compatible detail operation.")
            for feature_id in features:
                for action in self.features[feature_id].get('actions', []):
                    if action['operation'] not in available: continue
                    for capability,roles in [('terminal',('read','write','resize','close')),('file_browser',('read',))]:
                        if capability in action and any(action[capability][role] not in available for role in roles):
                            raise ConfigError(f'{name}: incompatible {capability} transport operation.')
            allowed = {operation for feature in features for operation in
                       [self.features[feature]["operation"], *(action["operation"] for action in self.features[feature].get("actions", []))]}
            for feature in (self.features[key] for key in features):
                allowed.update([feature.get("selector", {}).get("operation"), feature.get("details", {}).get("operation")])
                workflow = feature.get("workflow_by_provider", {}).get(provider, feature.get("workflow", {}))
                from backend.form_options import operations as option_operations
                workflow_operations = [action["operation"] for action in workflow.get("actions", [])]+option_operations(workflow,provider)
                if any(operation not in available for operation in workflow_operations):
                    raise ConfigError(f"{name}: feature has an incompatible workflow operation.")
                allowed.update(workflow_operations)
                related = related_operations(feature)
                if any(operation not in available for operation in related):
                    raise ConfigError(f"{name}: feature has an incompatible related operation.")
                allowed.update(related)
            self.targets[name] = (settings, state, provider, {key: value for key, value in available.items() if key in allowed})
        if not self.targets:
            raise ConfigError("Configure at least one dashboard target.")
        from backend.custom_pages import custom_pages
        self.pages = custom_pages(config, self.targets, self.operations, self.features)
        from backend.checks import environments, definitions
        self.environments = environments(config, self.targets, self.pages)
        placed_pages = {page for environment in self.environments for page in environment['pages']}
        for page in self.pages:
            if not page['top_level'] and page['id'] not in placed_pages:
                raise ConfigError(f"{page['id']}: an environment-only page must be listed in an environment's pages.")
        self.checks = definitions(config, self)
        from backend.batches import definitions as batch_definitions
        self.batches = batch_definitions(config, self)
        self.legacy_workspace = config.get("legacy_workspace")
        if self.legacy_workspace is not None and (not isinstance(self.legacy_workspace,str) or self.legacy_workspace not in self.targets):
            raise ConfigError("legacy_workspace must name a configured target.")
        auth = mapping(config.get("auth", {}), "auth")
        self.auth_config = dict(auth)
        if auth and auth.get("provider", "basic") != "basic":
            raise ConfigError("Unsupported authentication provider.")
        self.username = auth.get("username", "admin")
        if not isinstance(self.username, str) or not self.username or ":" in self.username:
            raise ConfigError("Invalid Basic Auth username.")
        self.password = read_credential(auth["password_file"]) if "password_file" in auth else None

    def public(self):
        targets = []
        for name, (settings, _, provider, operations) in self.targets.items():
            features = []
            for key in settings.get("features", []):
                info = self.features[key]
                feature = {field: info[field] for field in ("title", "description", "icon", "group", "manual", "rows", "columns", "details", "workflow", "cards", "panels", "children", "related", "environment", "filters", "selection_key", "refresh_interval") if field in info}
                if provider in info.get('workflow_by_provider',{}):feature['workflow']=info['workflow_by_provider'][provider]
                if provider in info.get("group_by_provider", {}):
                    feature["group"] = info["group_by_provider"][provider]
                if info.get("selector", {}).get("operation") in operations:
                    selector = deepcopy(info["selector"])
                    schema = operations[info["operation"]].get("inputs", {}).get(selector["input"], {})
                    if selector.get("all"):
                        try: arguments({selector['input']:schema},{selector['input']:selector['all']['value']})
                        except OperationError: selector.pop('all')
                    feature["selector"] = selector
                feature.update(id=key, operation=info["operation"], inputs=operations[info["operation"]].get("inputs", {}),
                               manual=bool(info.get("manual") or self.operations[info["operation"]].get("on_demand")))
                feature["actions"] = [dict(action, inputs=operations[action["operation"]].get("inputs", {}))
                                      for action in info.get("actions", []) if action["operation"] in operations]
                features.append(feature)
            targets.append({"id": name, "label": settings.get("label", name), "provider": provider, "features": features})
        return {"targets": targets, "legacy_workspace": self.legacy_workspace, "pages": self.pages, "environments": self.environments, "batches": self.batches}

    def probe(self, target_id):
        if target_id not in self.targets:
            raise OperationError("Unknown target.", 404)
        settings, state, _, _ = self.targets[target_id]
        probe = self.registry.connectors[settings["connection"]].probe
        if probe is None:
            raise OperationError("This adapter does not provide a connection test.", 409)
        probe(state)
        return {"ok": True}

    def run(self, target_id, operation, params):
        if target_id not in self.targets:
            raise OperationError("Unknown target.", 404)
        _, target, _, operations = self.targets[target_id]
        if operation not in operations:
            raise OperationError("Operation unavailable on this target.", 404)
        binding = operations[operation]
        inputs = arguments(binding.get("inputs", {}), params)
        token=CURRENT_TARGET.set(target_id)
        try:return self.registry.executors[binding["executor"]].execute(target, binding, inputs)
        finally:CURRENT_TARGET.reset(token)
