"""Credential profile forms produce ordinary revision-checked configuration drafts."""

import yaml

from backend.configuration.editor import documents
from backend.configuration_types import UniqueKeys, named
from backend.credentials import Credentials
from backend.errors import ConfigError, OperationError


def references(config, identifier):
    result = []
    for name, target in config.get("targets", {}).items():
        if target.get("credential") == identifier:
            result.append("Target " + name)
        if target.get("ssh_tunnel", {}).get("credential") == identifier:
            result.append("Tunnel " + name)
        if identifier in target.get("git_credentials", []):
            result.append("Git " + name)
        if identifier in target.get("registry_credentials", {}).values():
            result.append("Registry " + name)
    if config.get("auth", {}).get("bootstrap_credential") == identifier:
        result.append("Administrator bootstrap")
    return result


class CredentialEditor:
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
                "credentials", {}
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
            "credentials": [
                {
                    "id": key,
                    "profile": value,
                    "owners": owners.get(key, []),
                    "references": references(config, key),
                }
                for key, value in config.get("credentials", {}).items()
            ],
        }

    def draft(self, body):
        current, files, config, owners = self.snapshot()
        if body.get("revision") != current["revision"]:
            raise OperationError("Configuration changed. Read credentials again.", 409)
        identifier = body.get("id")
        try:
            named(identifier, "credentials")
        except ConfigError as error:
            raise OperationError(str(error)) from error
        existing = identifier in config.get("credentials", {})
        if body.get("create") is True and existing:
            raise OperationError("Credential ID already exists.", 409)
        if not body.get("create") and not existing:
            raise OperationError("Credential no longer exists.", 409)
        if body.get("remove") and references(config, identifier):
            raise OperationError(
                "Remove credential references before deleting this profile.", 409
            )
        owner = owners.get(identifier, [])
        if len(owner) > 1:
            raise OperationError(
                "Credential is defined in multiple documents. Consolidate it in the YAML editor first.",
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
        profiles = document.setdefault("credentials", {})
        if body.get("remove"):
            profiles.pop(identifier, None)
        else:
            profile = body.get("profile")
            try:
                Credentials({identifier: profile})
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
