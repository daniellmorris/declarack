"""Validated plain-text notification templates with an explicit, secret-free context."""

import re
from datetime import datetime, timezone
from string import Formatter
from urllib.parse import quote, urlsplit

from backend.configuration_types import mapping
from backend.errors import ConfigError

DEFAULTS = {
    "title": "Declarack: {check_title} {event}",
    "body": "Check: {check_title}\nTarget: {target}\nState: {state}",
    "base_url": "",
}
LIMITS = {"title": 240, "body": 4000}
VARIABLES = {
    "check_id": "Stable check ID",
    "check_title": "Check name",
    "target": "Target ID",
    "target_label": "Target display name",
    "state": "failing or healthy",
    "event": "failing or recovered",
    "checked_at": "Result timestamp in UTC (ISO 8601)",
    "duration_ms": "Probe execution duration in milliseconds, not outage duration",
    "failure_count": "Consecutive failed results",
    "success_count": "Consecutive successful results",
    "check_url": "Check details link; empty when no Declarack URL is configured",
}


def template(value, context):
    value = mapping(value, context)
    if set(value) - set(LIMITS):
        raise ConfigError(f"{context}: only title and body templates are supported.")
    for field, text in value.items():
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > LIMITS[field]
            or "\0" in text
        ):
            raise ConfigError(
                f"{context}.{field}: provide nonempty text up to {LIMITS[field]} characters."
            )
        parts = re.findall(r"\{\{|\}\}|\{[a-z_]+\}|[^{}]+", text)
        if "".join(parts) != text or any(
            part.startswith("{") and part != "{{" and part[1:-1] not in VARIABLES
            for part in parts
        ):
            raise ConfigError(
                f"{context}.{field}: use supported {{variable}} placeholders; formatting, conversions and expressions are not supported."
            )
    return dict(value)


def defaults(config):
    raw = dict(
        mapping(config.get("notification_defaults", {}), "notification_defaults")
    )
    base = raw.pop("base_url", "")
    if not isinstance(base, str) or len(base) > 2048:
        raise ConfigError(
            "notification_defaults.base_url must be an HTTP(S) Declarack URL or empty."
        )
    if base:
        try:
            parsed = urlsplit(base)
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.query
                or parsed.fragment
                or "?" in base
                or "#" in base
                or "\\" in base
                or any(ord(c) < 32 or ord(c) == 127 for c in base)
                or any(c.isspace() for c in base)
                or (parsed.port is not None and not 1 <= parsed.port <= 65535)
            ):
                raise ValueError()
        except ValueError:
            raise ConfigError(
                "notification_defaults.base_url must be an HTTP(S) Declarack URL without credentials, query or fragment."
            ) from None
    return {
        **DEFAULTS,
        **template(raw, "notification_defaults"),
        "base_url": base.rstrip("/"),
    }


def context(
    check,
    state,
    checked,
    duration_ms=0,
    failures=0,
    successes=0,
    base_url="",
    target_label=None,
):
    return {
        "check_id": check["id"],
        "check_title": check["title"],
        "target": check["target"],
        "target_label": target_label or check["target"],
        "state": state,
        "event": "recovered" if state == "healthy" else "failing",
        "checked_at": datetime.fromtimestamp(checked, timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
        "duration_ms": duration_ms,
        "failure_count": failures,
        "success_count": successes,
        "check_url": base_url.rstrip("/") + "/#/~checks/" + quote(check["id"], safe="")
        if base_url
        else "",
    }


def render(default_values, override, values):
    effective = {**default_values, **override}
    # Flat substitution only; context values are data and are never re-interpreted.
    result = {}
    for field, limit in LIMITS.items():
        parts = []
        remaining = limit
        for literal, name, _, _ in Formatter().parse(effective[field]):
            for text in (literal, str(values[name]) if name is not None else ""):
                parts.append(text[:remaining])
                remaining -= len(parts[-1])
            if not remaining:
                break
        result[field] = "".join(parts)
    return result


def contract():
    return {"defaults": DEFAULTS, "variables": VARIABLES, "limits": LIMITS}


def preview(body, dashboard):
    from backend.errors import OperationError

    state = body.get("state", "failing")
    if state not in ("failing", "healthy"):
        raise OperationError("Preview state must be failing or healthy.")
    key = body.get("check")
    if key is not None and (not isinstance(key, str) or key not in dashboard.checks):
        raise OperationError("Unknown active check for preview.", 404)
    check = (
        dashboard.checks[key]
        if key
        else {
            "id": "example-check",
            "title": "Example service",
            "target": "example-target",
        }
    )
    try:
        selected = defaults(
            {
                "notification_defaults": body.get(
                    "defaults", getattr(dashboard, "notification_defaults", DEFAULTS)
                )
            }
        )
        override = template(
            body.get("template", check.get("notification_template", {})),
            "notification_template",
        )
    except ConfigError as error:
        raise OperationError(str(error)) from error
    target = dashboard.targets.get(check["target"])
    values = context(
        check,
        state,
        1767268800,
        125,
        3 if state == "failing" else 0,
        2 if state == "healthy" else 0,
        selected["base_url"],
        target[0].get("label") if target else None,
    )
    return {**render(selected, override, values), "variables": values, "sample": True}
