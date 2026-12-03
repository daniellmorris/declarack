"""Reusable value presentation contracts; raw values remain unchanged."""

from backend.errors import ConfigError

FORMATS = {"number", "compact", "bytes", "duration", "percent", "latency"}


def value_format(value, context):
    options = {"type": value} if isinstance(value, str) else value
    if (
        not isinstance(options, dict)
        or set(options) - {"type", "precision"}
        or not isinstance(options.get("type"), str)
        or options["type"] not in FORMATS
    ):
        raise ConfigError(f"{context}: unknown value format or option.")
    if "precision" in options and (
        type(options["precision"]) is not int or not 0 <= options["precision"] <= 6
    ):
        raise ConfigError(f"{context}: format precision must be 0–6.")
