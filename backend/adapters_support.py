import json
import subprocess
import tempfile
from string import Formatter
from urllib.parse import quote, urlencode

import jsonata

from backend.errors import ConfigError, OperationError

MAX_OUTPUT = 2 * 1024 * 1024


def validate_template(template, schema):
    if not isinstance(template, str):
        raise ConfigError("Expected an argument template string.")
    try:
        parts = list(Formatter().parse(template))
    except ValueError as exc:
        raise ConfigError("Invalid argument template.") from exc
    for _, field, spec, conversion in parts:
        if field is not None and (field not in schema or spec or conversion or not schema[field].get("required", True)):
            raise ConfigError(f"Invalid template input {field!r}.")


def validate_request(binding, schema):
    path = binding.get("path")
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or any(c in path for c in "\r\n?#\\"):
        raise ConfigError("Request path must be relative to a configured API origin and start with /.")
    if any(segment in (".", "..") for segment in path.split("/")):
        raise ConfigError("Request path cannot contain dot segments.")
    if binding.get("method", "GET") not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        raise ConfigError("Unsupported request method.")
    validate_template(path, schema)
    query = binding.get("query", {})
    if not isinstance(query, dict):
        raise ConfigError("Request query must be a mapping.")
    for value in query.values():
        validate_template(str(value), schema)
    if "body_expression" in binding:
        expression = binding["body_expression"]
        if "body" in binding or not isinstance(expression, str) or len(expression) > 8192:
            raise ConfigError('Choose a body template or a JSONata body_expression under 8192 characters.')
        try: jsonata.Jsonata(expression, timeout=1000, stack=100, sequence=10000)
        except Exception as error: raise ConfigError(f'Invalid body_expression: {error}') from error
    transform_body(binding.get("body"), lambda value: validate_template(value, schema))


def transform_body(value, transform):
    if isinstance(value, dict):
        return {key: transform_body(item, transform) for key, item in value.items()}
    if isinstance(value, list):
        return [transform_body(item, transform) for item in value]
    return transform(value) if isinstance(value, str) else value


def request_body(binding, inputs):
    if "body_expression" in binding:
        try:
            return jsonata.Jsonata(binding["body_expression"], timeout=1000, stack=100, sequence=10000).evaluate(inputs)
        except Exception as error:
            raise OperationError(f'Could not map the request body: {error}') from error
    def substitute(template):
        name = template[1:-1]
        if template == "{" + name + "}" and name in inputs:
            return inputs[name]
        return template.format_map(inputs)
    return transform_body(binding.get("body"), substitute)


def request_path(binding, inputs):
    if any(str(value) in (".", "..") for value in inputs.values()):
        raise OperationError("Dot path segments are unavailable.")
    encoded = {key: quote(str(value), safe="") for key, value in inputs.items()}
    path = binding["path"].format_map(encoded)
    query = binding.get("query", {})
    return path + ("?" + urlencode({key: str(value).format_map(inputs) for key, value in query.items()}) if query else "")


def command_arguments(binding, inputs):
    return [argument.format_map(inputs) for argument in binding["command"]]


def validate_command(binding, schema):
    command = binding.get("command")
    if not isinstance(command, list) or not command or not isinstance(command[0], str) or not command[0] or "{" in command[0]:
        raise ConfigError("Specify a command with a fixed executable.")
    for argument in command:
        validate_template(argument, schema)
    if binding.get("output", "json") not in ("json", "json_lines", "text", "agent_json"):
        raise ConfigError("Unsupported command output format.")


def decode_output(raw, mode):
    try:
        text = raw.decode()
        if mode == "text":
            return {"text": text}
        if mode == "json_lines":
            return {"items": [json.loads(line) for line in text.splitlines() if line.strip()]}
        return json.loads(text)
    except (UnicodeError, ValueError) as exc:
        raise OperationError("Operation returned invalid structured output.", 502) from exc


def run_command(command, *, script=b"", timeout=20, env=None, classify_failure=None):
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(command, input=script, stdout=output, stderr=errors if classify_failure else subprocess.DEVNULL, timeout=timeout, check=False, **({"env":env} if env is not None else {}))
        except subprocess.TimeoutExpired as exc:
            raise OperationError("Command timed out.", 504) from exc
        except OSError as exc:
            raise OperationError("Could not start the configured executable.", 502) from exc
        if result.returncode:
            if classify_failure:
                errors.seek(max(0, errors.tell() - 65536))
                raise OperationError(classify_failure(errors.read().decode(errors="replace")), 502)
            raise OperationError(f"Command exited with status {result.returncode}.", 502)
        output.seek(0)
        raw = output.read(MAX_OUTPUT + 1)
    if len(raw) > MAX_OUTPUT:
        raise OperationError("Command result exceeds 2 MiB.", 502)
    return raw
