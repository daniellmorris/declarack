"""Adapter role templates produce ordinary reviewed configuration documents."""

import re

import yaml

from backend.auth.policy import ADMIN, supported
from backend.configuration.editor import documents
from backend.configuration_types import UniqueKeys
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError


def validate(definition, context):
    if (
        set(definition) - {"label", "description", "operations"}
        or not isinstance(definition.get("label"), str)
        or not definition["label"].strip()
        or len(definition["label"]) > 120
        or not isinstance(definition.get("description", ""), str)
        or not isinstance(definition.get("operations"), list)
        or not definition["operations"]
        or len(definition["operations"]) > 500
        or any(
            not isinstance(op, str) or op.startswith("system.")
            for op in definition["operations"]
        )
        or len(set(definition["operations"])) != len(definition["operations"])
    ):
        raise ConfigError(
            f"{context}: role template requires label, description and explicit unique target operations."
        )


class RoleTemplateEditor:
    def __init__(self, editor):
        self.editor = editor

    def snapshot(self):
        current = self.editor.settings.read()
        files = current.get("files") or [
            {"path": self.editor.settings.path.name, "yaml": current["yaml"]}
        ]
        current["config"] = documents(files)
        dashboard = Dashboard(current["config"], self.editor.dashboard.registry)
        return current, dashboard

    def catalog(self):
        current, dashboard = self.snapshot()
        return {
            "revision": current["revision"],
            "pending_activation": current.get("pending_activation", False),
            "anonymous": {"enabled": dashboard.policy.anonymous.enabled,
                          "roles": dashboard.policy.anonymous.roles,
                          "pages": dashboard.policy.anonymous.pages,
                          "checks": dashboard.policy.anonymous.checks},
            "roles": [
                {"id": key, **value} for key, value in dashboard.policy.roles.items()
            ],
            "editable": bool(current.get("editable") or current.get("writable")),
            "directory": bool(current.get("directory")),
            "files": [f["path"] for f in current.get("files", [])],
            "templates": [
                {
                    "id": key,
                    **value,
                    "targets": [
                        {"id": target, "label": config.get("label", target)}
                        for target, (
                            config,
                            _,
                            _,
                            operations,
                        ) in dashboard.targets.items()
                        if all(
                            op in operations and supported(operations[op])
                            for op in value["operations"]
                        )
                    ],
                }
                for key, value in dashboard.registry.role_templates.items()
            ],
        }

    def draft(self, body):
        current, dashboard = self.snapshot()
        if body.get("revision") != current["revision"]:
            raise OperationError(
                "Configuration changed. Read role templates again.", 409
            )
        template_id = body.get("template")
        template = (
            dashboard.registry.role_templates.get(template_id)
            if isinstance(template_id, str)
            else None
        )
        if template is None:
            raise OperationError("Unknown role template.", 404)
        identifier = body.get("id")
        if (
            not isinstance(identifier, str)
            or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", identifier)
            or identifier in (ADMIN, "admin")
        ):
            raise OperationError(
                "Choose a non-reserved lowercase role ID, up to 64 characters."
            )
        if identifier in current["config"].get("roles", {}):
            raise OperationError(
                "Role ID already exists. Templates only create new roles.", 409
            )
        label = body.get("label")
        if not isinstance(label, str) or not label.strip() or len(label) > 120:
            raise OperationError("Provide a role label up to 120 characters.")
        targets = body.get("targets")
        if (
            not isinstance(targets, list)
            or not targets
            or any(not isinstance(t, str) for t in targets)
            or len(set(targets)) != len(targets)
        ):
            raise OperationError("Choose one or more unique target IDs.")
        for target in targets:
            operations = dashboard.targets.get(target, (None, None, None, {}))[3]
            if not all(
                op in operations and supported(operations[op])
                for op in template["operations"]
            ):
                raise OperationError(
                    "Every selected target must enable all template operations."
                )
        files = current.get("files") or [
            {"path": self.editor.settings.path.name, "yaml": current["yaml"]}
        ]
        path = body.get("path") if current.get("directory") else files[0]["path"]
        if not isinstance(path, str) or not path:
            raise OperationError("Choose a configuration document.")
        source = next((f for f in files if f["path"] == path), None)
        document = (
            (yaml.load(source["yaml"], Loader=UniqueKeys) or {}) if source else {}
        )
        role = {
            "label": label,
            "grants": [
                {"targets": targets, "operations": list(template["operations"])}
            ],
        }
        document.setdefault("roles", {})[identifier] = role
        draft = {
            "revision": current["revision"],
            "path": path,
            "existing": source is not None,
            "yaml": yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        }
        review = self.editor.review(draft)
        merged = yaml.load(review["merged_yaml"], Loader=UniqueKeys)
        if merged["roles"][identifier] != role:
            raise OperationError(
                "A later document overrides this role. Choose a later filename.", 409
            )
        return {"draft": draft, "review": review}
