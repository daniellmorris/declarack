"""Notification profile forms produce ordinary revision-checked configuration drafts."""

import hashlib
import json

import yaml

from backend.configuration.editor import (
    activation,
    changed_entries,
    difference,
    documents,
)
from backend.configuration.managed import DatabaseSettings
from backend.configuration_types import UniqueKeys, named
from backend.errors import ConfigError, OperationError
from backend.notification_templates import contract
from backend.notifications import definitions


def references(config, identifier):
    return [
        "Check " + key
        for key, value in config.get("checks", {}).items()
        if identifier in value.get("notify", [])
    ]


def routing_source(documents, check):
    owner = None
    for path, document in reversed(documents.items()):
        if "checks" not in document:
            continue
        definitions = document["checks"]
        if not isinstance(definitions, dict):
            break
        if check not in definitions:
            continue
        definition = definitions[check]
        if not isinstance(definition, dict):
            break
        if "notify" in definition:
            return path
        if owner is None:
            owner = path
    return owner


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
            "template_defaults": config.get("notification_defaults", {}),
            "template_contract": contract(),
            "template_owners": [
                file["path"]
                for file in files
                if "notification_defaults"
                in (yaml.load(file["yaml"], Loader=UniqueKeys) or {})
            ],
            "has_targets": bool(config.get("targets")),
            "checks": [
                {
                    "id": key,
                    "title": value.get("title", key),
                    "target": value["target"],
                    "notify": value.get("notify", []),
                    "notification_template": value.get("notification_template", {}),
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

    def destination_routing(self, body, *, save=False):
        settings = self.editor.settings
        if not isinstance(settings, DatabaseSettings):
            raise OperationError(
                "Routing several checks requires database-managed configuration.", 409
            )
        current, files, config, _ = self.snapshot()
        revision = body.get("revision")
        if revision != current["revision"]:
            raise OperationError(
                "Configuration changed. Read notifications again.", 409
            )
        if not (current["editable"] or current["writable"]):
            raise OperationError("Configuration editing is disabled.", 409)

        destination = body.get("destination")
        if not isinstance(destination, str) or destination not in config.get(
            "notifications", {}
        ):
            raise OperationError("Unknown notification destination.", 404)
        selected = body.get("checks")
        if (
            not isinstance(selected, list)
            or not selected
            or any(not isinstance(key, str) for key in selected)
            or len(set(selected)) != len(selected)
        ):
            raise OperationError("Choose one or more unique checks.")
        checks = config.get("checks", {})
        if any(key not in checks for key in selected):
            raise OperationError("One or more selected checks no longer exist.", 404)

        original = {file["path"]: file["yaml"] for file in files}
        parsed = {
            path: yaml.load(original[path], Loader=UniqueKeys) or {}
            for path in sorted(original)
        }
        edited_paths = set()
        for key in sorted(selected):
            destinations = checks[key].get("notify", [])
            if destination in destinations:
                continue
            path = routing_source(parsed, key)
            if path is None:
                raise OperationError("This check has no editable source document.", 409)
            definitions = parsed[path]["checks"]
            definitions[key] = {
                **definitions[key],
                "notify": [*destinations, destination],
            }
            edited_paths.add(path)

        if not edited_paths:
            raise OperationError("The selected checks already use this destination.")
        updates = {
            path: yaml.safe_dump(parsed[path], sort_keys=False, allow_unicode=True)
            for path in sorted(edited_paths)
        }
        identity = {
            "revision": revision,
            "destination": destination,
            "checks": sorted(selected),
            "updates": updates,
        }
        digest = hashlib.sha256(
            json.dumps(identity, sort_keys=True).encode()
        ).hexdigest()
        proposed, candidate = settings.proposed_updates(updates, revision)
        merged = proposed["config"]
        for key in selected:
            expected = checks[key].get("notify", [])
            if destination not in expected:
                expected = [*expected, destination]
            if merged["checks"][key].get("notify") != expected:
                raise OperationError(
                    "A configuration file overrides this routing. Review the check in YAML.",
                    409,
                )

        if save:
            if body.get("digest") != digest:
                raise OperationError(
                    "Review these routing changes again before saving.", 409
                )
            return {**settings.update_documents(updates, revision), "local": True}

        return {
            "valid": True,
            "changed": True,
            "digest": digest,
            "managed": True,
            "local": True,
            "save_label": "Save configuration",
            "sections": [
                {"section": "checks", **changed_entries(checks, merged["checks"])}
            ],
            "warnings": activation(candidate, self.editor.dashboard),
            "source_diffs": [
                {"path": path, "diff": difference(original[path], content, path)}
                for path, content in updates.items()
            ],
            "effective_diff": difference(
                current["yaml"], proposed["yaml"], "Merged configuration"
            ),
            "merged_yaml": proposed["yaml"],
        }

    def templates(self, body):
        current, files, config, _ = self.snapshot()
        if body.get("revision") != current["revision"]:
            raise OperationError(
                "Configuration changed. Read notifications again.", 409
            )
        key = body.get("check")
        if key is not None and (
            not isinstance(key, str) or key not in config.get("checks", {})
        ):
            raise OperationError("Unknown check.", 404)
        owners = [
            file
            for file in files
            if (
                key
                in (yaml.load(file["yaml"], Loader=UniqueKeys) or {}).get("checks", {})
                if key
                else "notification_defaults"
                in (yaml.load(file["yaml"], Loader=UniqueKeys) or {})
            )
        ]
        if len(owners) > 1:
            raise OperationError(
                "Consolidate this template configuration in one document before editing.",
                409,
            )
        path = owners[0]["path"] if owners else body.get("path")
        if not current.get("directory"):
            path = files[0]["path"]
        if not path:
            raise OperationError("Choose a configuration document.")
        source = next((file for file in files if file["path"] == path), None)
        document = yaml.load(source["yaml"], Loader=UniqueKeys) or {} if source else {}
        from backend.notification_templates import defaults, template

        try:
            value = template(body.get("template", {}), "notification_template")
            if key:
                if value:
                    document["checks"][key]["notification_template"] = value
                else:
                    document["checks"][key].pop("notification_template", None)
            else:
                document["notification_defaults"] = {
                    **value,
                    "base_url": body.get("base_url", ""),
                }
                defaults(document)
        except ConfigError as error:
            raise OperationError(str(error)) from error
        draft = {
            "revision": current["revision"],
            "path": path,
            "existing": source is not None,
            "yaml": yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        }
        return {"draft": draft, "review": self.editor.review(draft)}
