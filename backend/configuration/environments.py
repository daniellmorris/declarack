"""Structured environment drafts, written through the shared configuration editor."""

import yaml

from backend.configuration.editor import documents
from backend.configuration_types import UniqueKeys, mapping, named
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError


class EnvironmentEditor:
    def __init__(self, editor):
        self.editor = editor

    def snapshot(self):
        try:
            return self._snapshot()
        except (ConfigError, yaml.YAMLError) as error:
            raise OperationError(str(error)) from error

    def _snapshot(self):
        current = self.editor.settings.read()
        files = current.get("files") or [
            {"path": self.editor.settings.path.name, "yaml": current["yaml"]}
        ]
        merged = documents(files)
        dashboard = Dashboard(merged, self.editor.dashboard.registry)
        owners = {}
        for file in files:
            data = yaml.load(file["yaml"], Loader=UniqueKeys) or {}
            for key in data.get("environments", {}):
                owners.setdefault(key, []).append(file["path"])
        return current, files, merged, dashboard, owners

    def catalog(self):
        current, files, _, dashboard, owners = self.snapshot()
        return {
            "revision": current["revision"],
            "managed": current.get("managed",False),
            "pending_activation": current.get("pending_activation",False),
            "directory": bool(current.get("directory")),
            "editable": bool(current.get("editable") or current.get("writable")),
            "files": [file["path"] for file in files],
            "environments": [
                {**environment, "owners": owners.get(environment["id"], [])}
                for environment in dashboard.environments
            ],
            "targets": [
                {"id": key, "label": value[0].get("label", key)}
                for key, value in dashboard.targets.items()
            ],
            "pages": [
                {"id": page["id"], "label": page["title"]} for page in dashboard.pages
            ],
            "batches": [
                {"id": batch["id"], "label": batch["title"]}
                for batch in dashboard.batches
            ],
        }

    def draft(self, body):
        current, files, merged, dashboard, owners = self.snapshot()
        if body.get("revision") != current["revision"]:
            raise OperationError(
                "The source changed. Read environments again before reviewing.", 409
            )
        identifier = body.get("id")
        try:
            named(identifier, "environment")
            definition = mapping(body.get("environment"), "environment")
        except ConfigError as error:
            raise OperationError(str(error)) from error
        allowed = {"label", "targets", "pages", "batches", "navigation"}
        if set(definition) - allowed:
            raise OperationError("Unsupported environment setting.")
        known = {environment["id"] for environment in dashboard.environments}
        if body.get("create") is True and identifier in known:
            raise OperationError("That environment ID already exists.", 409)
        if body.get("create") is not True and identifier not in known:
            raise OperationError(
                "Environment no longer exists. Read environments again.", 409
            )
        paths = owners.get(identifier, [])
        if len(paths) > 1:
            raise OperationError(
                "This environment is defined in multiple files. Consolidate it in the YAML editor first.",
                409,
            )
        path = paths[0] if paths else body.get("path")
        if not current.get("directory"):
            path = files[0]["path"]
        if not isinstance(path, str) or not path:
            raise OperationError("Choose a source file for this environment.")
        source = next((file for file in files if file["path"] == path), None)
        document = yaml.load(source["yaml"], Loader=UniqueKeys) if source else {}
        document = {} if document is None else document
        # Introducing explicit groups must retain the automatically generated groups.
        if "environments" not in merged:
            document["environments"] = {
                environment["id"]: {
                    key: value for key, value in environment.items() if key != "id"
                }
                for environment in dashboard.environments
            }
        document.setdefault("environments", {})[identifier] = definition
        draft = {
            "revision": current["revision"],
            "path": path,
            "existing": source is not None,
            "yaml": yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        }
        review = self.editor.review(draft)
        return {"draft": draft, "review": review}
