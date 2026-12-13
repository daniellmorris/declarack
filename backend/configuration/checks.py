"""Check setup projects configured workflows into ordinary reviewed source drafts."""

from copy import deepcopy

import yaml

from backend.checks import definitions, eligible_operations, probe
from backend.configuration.editor import documents
from backend.configuration_types import UniqueKeys, named
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError
from backend.input_schema import form_fields
from backend.workflow_schema import validate_workflow

CONNECTION = "~connection"


class CheckEditor:
    def __init__(self, editor):
        self.editor = editor

    def snapshot(self, revision=None):
        current = self.editor.settings.read()
        if revision is not None and revision != current["revision"]:
            raise OperationError("Configuration changed. Reopen check setup.", 409)
        files = current.get("files") or [
            {"path": self.editor.settings.path.name, "yaml": current["yaml"]}
        ]
        config = documents(files)
        dashboard = Dashboard(config, self.editor.dashboard.registry)
        return current, files, config, dashboard

    def options(self, body):
        _, _, _, dashboard = self.snapshot()
        if body.get("kind") == "targets":
            return [
                {"id": key, "title": value[0].get("label", key)}
                for key, value in dashboard.targets.items()
            ]
        target = body.get("target")
        if target not in dashboard.targets:
            raise OperationError("Choose a configured target.")
        options = [{"id": CONNECTION, "title": "Connection test"}]
        options.extend(
            {"id": key, "title": operation.get("title", key)}
            for key, operation in eligible_operations(dashboard, target).items()
        )
        return options

    def catalog(self, identifier=None):
        if identifier:
            return self.form({"id": identifier})
        current, _, _, dashboard = self.snapshot()
        return {
            "form": dashboard.configuration_forms["checks-select"],
            "needs_target": not dashboard.targets,
            "entry": {"revision": current["revision"]},
            "creating": True,
            "editable": bool(current.get("editable") or current.get("writable")),
            "pending_activation": current.get("pending_activation", False),
        }

    def form(self, body):
        current, files, config, dashboard = self.snapshot(body.get("revision"))
        identifier = body.get("id")
        profile = config.get("checks", {}).get(identifier, {})
        if identifier and not profile:
            raise OperationError("Check no longer exists.", 404)
        target = profile.get("target", body.get("target"))
        operation = profile.get("operation", body.get("operation"))
        if operation == CONNECTION:
            operation = None
        if not any(
            option["id"] == (operation or CONNECTION)
            for option in self.options({"target": target})
        ):
            raise OperationError("Choose an eligible check operation.")
        owners = [
            file["path"]
            for file in files
            if identifier
            in (yaml.load(file["yaml"], Loader=UniqueKeys) or {}).get("checks", {})
        ]
        if len(owners) > 1:
            raise OperationError(
                "Consolidate this check in one document in Settings before editing.",
                409,
            )
        schema = (
            dashboard.operations[operation]["bindings"][
                dashboard.targets[target][2]
            ].get("inputs", {})
            if operation
            else {}
        )
        definition = deepcopy(dashboard.configuration_forms["checks-edit"])
        definition["fields"].extend(form_fields(schema))
        validate_workflow(definition, "checks-edit")
        normalized = dashboard.checks.get(identifier, {})
        destinations = [
            {"id": key, "title": value.get("label", key)}
            for key, value in config.get("notifications", {}).items()
        ]
        entry = {
            **profile,
            "every": normalized.get("every", 60),
            **(
                {
                    field: normalized[field]
                    for field in (
                        "title",
                        "failure_threshold",
                        "recovery_threshold",
                        "enabled",
                        "healthy",
                    )
                }
                if identifier
                else {}
            ),
            "id": identifier or "",
            "revision": current["revision"],
            "target": target,
            "operation": operation,
            "has_operation": bool(operation),
            "profile": profile,
            "input_keys": list(schema),
            "destinations": destinations,
            "notify": profile.get("notify", []),
            "path": owners[0]
            if owners
            else "50-checks.yaml"
            if current.get("directory")
            else files[0]["path"],
        }
        entry.update(
            {
                "input_" + key: profile.get("inputs", {}).get(
                    key,
                    spec.get(
                        "default",
                        []
                        if spec["type"] == "list"
                        else {}
                        if spec["type"] == "object"
                        else False
                        if spec["type"] == "boolean"
                        else "",
                    ),
                )
                for key, spec in schema.items()
            }
        )
        return {
            "form": definition,
            "entry": entry,
            "creating": not bool(identifier),
            "editable": bool(current.get("editable") or current.get("writable")),
            "pending_activation": current.get("pending_activation", False),
        }

    def draft(self, body):
        current, files, config, dashboard = self.snapshot(body.get("revision"))
        if body.get("revision") != current["revision"]:
            raise OperationError("Configuration changed. Reopen check setup.", 409)
        identifier = body.get("id")
        try:
            named(identifier, "checks")
        except ConfigError as error:
            raise OperationError(str(error)) from error
        existing = identifier in config.get("checks", {})
        if bool(body.get("create")) == existing:
            raise OperationError(
                "Check ID already exists." if existing else "Check no longer exists.",
                409,
            )
        owners = [
            file
            for file in files
            if identifier
            in (yaml.load(file["yaml"], Loader=UniqueKeys) or {}).get("checks", {})
        ]
        if len(owners) > 1:
            raise OperationError(
                "Consolidate this check in one document in Settings before editing.",
                409,
            )
        path = owners[0]["path"] if owners else body.get("path")
        if not current.get("directory"):
            path = files[0]["path"]
        source = next((file for file in files if file["path"] == path), None)
        document = (
            (yaml.load(source["yaml"], Loader=UniqueKeys) or {}) if source else {}
        )
        profile = body.get("profile")
        try:
            definitions({"checks": {identifier: profile}}, dashboard)
        except ConfigError as error:
            raise OperationError(str(error)) from error
        document.setdefault("checks", {})[identifier] = profile
        draft = {
            "revision": current["revision"],
            "path": path,
            "existing": source is not None,
            "yaml": yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        }
        return {
            "draft": draft,
            "review": self.editor.review(draft),
            "changes": {
                "before": config.get("checks", {}).get(identifier),
                "after": profile,
                "warnings": [
                    "Saving does not activate this check. Activate configuration after saving."
                ],
            },
        }

    def test(self, body):
        # Review first: validate exactly the same candidate, inputs and safety rules.
        self.draft(body)
        _, _, _, dashboard = self.snapshot(body.get("revision"))
        value = definitions({"checks": {body["id"]: body["profile"]}}, dashboard)[
            body["id"]
        ]
        ok = probe(dashboard, value)
        return {
            "ok": ok,
            "message": "Probe passed. No result or alert recorded."
            if ok
            else "Health condition returned false. No result or alert recorded.",
        }
