"""Installation-configurable workflows rendered by the shared form engine."""

from copy import deepcopy
from pathlib import Path

from backend.configuration_types import load_yaml, mapping, named
from backend.errors import ConfigError
from backend.workflow_schema import validate_workflow


def definitions(config, adapter_forms=None):
    builtins = load_yaml(Path(__file__).with_name("forms.yaml"))
    builtins.update(deepcopy(adapter_forms or {}))
    custom = mapping(config.get("configuration_forms", {}), "configuration_forms")
    for name, definition in custom.items():
        named(name, "configuration_forms")
        builtins[name] = mapping(definition, name)
    for name, definition in builtins.items():
        validate_workflow(definition, name)
        if definition.get("purpose") == "notification":
            from backend.view_schema import expression
            expression(definition.get("profile"), name)
        if not isinstance(definition.get("actions", []), list):
            raise ConfigError(f"{name}: form actions must be a list.")
    return deepcopy(builtins)
