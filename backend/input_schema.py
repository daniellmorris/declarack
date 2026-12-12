"""Declaration and execution-time validation of operation inputs."""

import json
import re
from copy import deepcopy

from backend.configuration_types import mapping, named
from backend.errors import ConfigError, OperationError


def arguments(schema, supplied):
    if not isinstance(supplied, dict) or set(supplied) - schema.keys():
        raise OperationError("Provide only the declared input fields.")
    result = {}
    supplied = {
        **{
            name: deepcopy(field["default"])
            for name, field in schema.items()
            if "default" in field
        },
        **supplied,
    }
    for name, field in schema.items():
        if name not in supplied:
            if field.get("required", True):
                raise OperationError(f"Missing input {name}.")
            continue
        value = supplied[name]
        kind = field["type"]
        if kind == "integer":
            valid = type(value) is int and field.get("min", 0) <= value <= field.get(
                "max", 1000
            )
        elif kind == "boolean":
            valid = type(value) is bool
        elif kind == "text":
            valid = (
                isinstance(value, str)
                and len(value.encode()) <= 700 * 1024
                and "\0" not in value
            )
        elif kind == "list":
            valid = isinstance(value, list) and len(value) <= field.get("max_items", 20)
        elif kind == "object":
            try:
                valid = (
                    isinstance(value, dict)
                    and len(json.dumps(value, allow_nan=False).encode()) <= 700 * 1024
                )
            except (ValueError, TypeError):
                valid = False
        else:
            valid = isinstance(value, str) and len(value) <= 512 and "\0" not in value
            if valid and kind == "choice":
                valid = value in field["choices"]
            if valid and "pattern" in field:
                valid = re.fullmatch(field["pattern"], value) is not None
            if valid:
                valid = len(value) >= field.get("min_length", 0) and len(
                    value
                ) <= field.get("max_length", 512)
        if not valid:
            raise OperationError(f"Invalid input {name}.")
        result[name] = value
    return result


def input_schema(fields, context):
    for name, field in mapping(fields, context).items():
        named(name, context)
        field = mapping(field, name)
        kind = field.get("type")
        if kind not in (
            "string",
            "integer",
            "boolean",
            "choice",
            "text",
            "list",
            "object",
        ):
            raise ConfigError(f"{context}: unsupported input type for {name}.")
        if "pattern" in field:
            if (
                kind != "string"
                or not isinstance(field["pattern"], str)
                or len(field["pattern"]) > 256
            ):
                raise ConfigError(f"{context}: invalid string pattern.")
            try:
                re.compile(field["pattern"])
            except re.error as error:
                raise ConfigError(f"{context}: invalid string pattern.") from error
        for key in ("min_length", "max_length"):
            if key in field and (
                kind not in ("string", "choice")
                or type(field[key]) is not int
                or not 0 <= field[key] <= 512
            ):
                raise ConfigError(f"{context}: invalid string length constraint.")
        if field.get("min_length", 0) > field.get("max_length", 512):
            raise ConfigError(f"{context}: reversed string length constraints.")
        if "max_items" in field and (
            kind != "list"
            or type(field["max_items"]) is not int
            or not 1 <= field["max_items"] <= 1000
        ):
            raise ConfigError(f"{context}: invalid list max_items.")
        if "default" in field:
            try:
                arguments(
                    {
                        name: {
                            key: value
                            for key, value in field.items()
                            if key != "default"
                        }
                    },
                    {name: field["default"]},
                )
            except (OperationError, TypeError, ValueError) as error:
                raise ConfigError(
                    f"{context}: invalid input default: {error}"
                ) from error
        if kind == "choice":
            choices = field.get("choices")
            if (
                not isinstance(choices, list)
                or not choices
                or not all(isinstance(value, str) for value in choices)
            ):
                raise ConfigError(f"{context}: {name} requires a list of choices.")
        if kind == "integer" and (
            type(field.get("min", 0)) is not int
            or type(field.get("max", 1000)) is not int
            or field.get("min", 0) > field.get("max", 1000)
        ):
            raise ConfigError(f"{context}: invalid integer bounds for {name}.")
    return fields


def form_fields(schema, section="probe"):
    """Project declared operation inputs into reusable workflow controls."""
    result = []
    for key, spec in schema.items():
        kind = spec["type"]
        field = {
            "key": "input_" + key,
            "label": key.replace("_", " ").capitalize(),
            "section": section,
            "required": spec.get("required", True),
        }
        field["type"] = {
            "integer": "number",
            "boolean": "checkbox",
            "choice": "select",
            "text": "textarea",
            "list": "json",
            "object": "json",
        }.get(kind, "text")
        if kind == "integer":
            field.update(
                integer=True, min=spec.get("min", 0), max=spec.get("max", 1000)
            )
        if kind == "choice":
            field["choices"] = {value: value for value in spec["choices"]}
        if kind in ("object", "list"):
            field["json_type"] = "array" if kind == "list" else "object"
        for constraint in ("pattern", "max_length"):
            if constraint in spec:
                field[constraint] = spec[constraint]
        result.append(field)
    return result
