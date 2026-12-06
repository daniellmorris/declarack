"""Notification profile forms produce ordinary revision-checked configuration drafts."""

import yaml

from backend.configuration.editor import documents
from backend.configuration_types import UniqueKeys, named
from backend.errors import ConfigError, OperationError
from backend.notifications import definitions


def references(config, identifier):
    return [
        "Check " + key
        for key, value in config.get("checks", {}).items()
        if identifier in value.get("notify", [])
    ]


class NotificationEditor:
    def __init__(self, editor):
        self.editor = editor

    def snapshot(self):
        current = self.editor.settings.read()
        files = current.get("files") or [
            {"path": self.editor.settings.path.name, "yaml": current["yaml"]}
        ]
        owners = {}
        for file in files:
            for identifier in (yaml.load(file["yaml"], Loader=UniqueKeys) or {}).get(
                "notifications", {}
            ):
                owners.setdefault(identifier, []).append(file["path"])
        return current, files, documents(files), owners

    def catalog(self):
        current, files, config, owners = self.snapshot()
        return {
            "revision": current["revision"],
            "managed": current.get("managed", False),
            "pending_activation": current.get("pending_activation", False),
            "editable": bool(current.get("editable") or current.get("writable")),
            "directory": current.get("directory", False),
            "files": [f["path"] for f in files],
            "checks": [
                {
                    "id": key,
                    "title": value.get("title", key),
                    "notify": value.get("notify", []),
                }
                for key, value in config.get("checks", {}).items()
            ],
            "notifications": [
                {
                    "id": key,
                    "profile": value,
                    "owners": owners.get(key, []),
                    "references": references(config, key),
                }
                for key, value in config.get("notifications", {}).items()
            ],
        }

    def draft(self, body):
        current, files, config, owners = self.snapshot()
        if body.get("revision") != current["revision"]:
            raise OperationError(
                "Configuration changed. Read notifications again.", 409
            )
        identifier = body.get("id")
        try:
            named(identifier, "notifications")
        except ConfigError as error:
            raise OperationError(str(error)) from error
        existing = identifier in config.get("notifications", {})
        if body.get("create") is True and existing:
            raise OperationError("Notification ID already exists.", 409)
        if not body.get("create") and not existing:
            raise OperationError("Notification no longer exists.", 409)
        if body.get("remove") and references(config, identifier):
            raise OperationError(
                "Remove notification references before deleting this profile.", 409
            )
        owner = owners.get(identifier, [])
        if len(owner) > 1:
            raise OperationError(
                "Notification is defined in multiple documents. Consolidate it in the YAML editor first.",
                409,
            )
        path = owner[0] if owner else body.get("path")
        if not current.get("directory"):
            path = files[0]["path"]
        if not path:
            raise OperationError("Choose a configuration document.")
        source = next((f for f in files if f["path"] == path), None)
        document = (
            (yaml.load(source["yaml"], Loader=UniqueKeys) or {}) if source else {}
        )
        profiles = document.setdefault("notifications", {})
        if body.get("remove"):
            profiles.pop(identifier, None)
        else:
            profile = body.get("profile")
            try:
                definitions(
                    {"notifications": {identifier: profile}},
                    self.editor.dashboard.registry,
                )
            except ConfigError as error:
                raise OperationError(str(error)) from error
            profiles[identifier] = profile
        draft = {
            "revision": current["revision"],
            "path": path,
            "existing": source is not None,
            "yaml": yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        }
        return {
            "draft": draft,
            "review": self.editor.review(draft),
            "remove": body.get("remove") is True,
        }

    def routing(self, body):
        current, files, config, _ = self.snapshot()
        if body.get("revision") != current["revision"]:
            raise OperationError(
                "Configuration changed. Read notifications again.", 409
            )
        key = body.get("check")
        if not isinstance(key, str) or key not in config.get("checks", {}):
            raise OperationError("Unknown check.", 404)
        owners = [
            file
            for file in files
            if key
            in (yaml.load(file["yaml"], Loader=UniqueKeys) or {}).get("checks", {})
        ]
        if len(owners) != 1:
            raise OperationError(
                "Consolidate this check in one document before changing notification routing.",
                409,
            )
        source = owners[0]
        document = yaml.load(source["yaml"], Loader=UniqueKeys)
        document["checks"][key]["notify"] = body.get("notify")
        draft = {
            "revision": current["revision"],
            "path": source["path"],
            "existing": True,
            "yaml": yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        }
        return {"draft": draft, "review": self.editor.review(draft)}
