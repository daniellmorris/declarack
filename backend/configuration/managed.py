"""Database-owned configuration documents, saved/active revisions and source import."""

import hashlib
import json
import time
import zlib
from pathlib import Path
from threading import RLock

import yaml

from backend.configuration.editor import documents
from backend.configuration_loader import MAX_BYTES, MAX_FILES
from backend.configuration_store import FileSettings, FolderSettings
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError


def local_settings(settings):
    return type(settings) in (FileSettings, FolderSettings) or isinstance(
        settings, DatabaseSettings
    )


def snapshot(files, directory):
    if (
        not files
        or len(files) > MAX_FILES
        or sum(len(f["yaml"].encode()) for f in files) > MAX_BYTES
    ):
        raise OperationError(
            "Configuration must contain 1–256 documents totalling at most 1 MiB."
        )
    files = sorted(files, key=lambda f: f["path"])
    merged = documents(files)
    revision = hashlib.sha256(
        json.dumps(
            {"files": files, "directory": directory}, sort_keys=True, ensure_ascii=False
        ).encode()
    ).hexdigest()
    return {
        "files": files,
        "config": merged,
        "revision": revision,
        "directory": directory,
        "yaml": yaml.safe_dump(merged, sort_keys=False)
        if directory
        else files[0]["yaml"],
    }


class DatabaseSettings(FolderSettings):
    """Virtual YAML files. Filesystem changes happen only during import/write-back."""

    def __init__(
        self,
        source,
        storage,
        registry,
        *,
        force=False,
        write_back=False,
        editable=True,
        seed=None,
    ):
        self.source, self.path, self.registry = source, source.path, registry
        self.lock = RLock()
        self.writable = self.creatable = editable
        self.write_back = write_back
        self.documents = storage.documents("framework.configuration")
        if write_back and type(source) not in (FileSettings, FolderSettings):
            raise ConfigError(
                "DECLARACK_CONFIG_WRITE_BACK supports local file/folder sources only. Publish Git/Swarm sources explicitly."
            )
        row = self.documents.get_json("state")
        if row and row.get("writeback"):
            self._recover()
            row = self.documents.get_json("state")
        if row is None or force:
            self.import_source(seed=seed if row is None else None)
        self.directory = self.state()["directory"]
        self.creatable = editable and self.directory
        self.history_identity = self.state()["history_identity"]

    def _prune(self):
        from backend.configuration.history import ConfigurationHistory

        state = self.state()
        retained = {state["saved"], state["active"], state.get("source_document")}
        retained.update(
            item["revision"]
            for item in ConfigurationHistory(self.documents.storage).list(self)
        )
        if state.get("writeback"):
            retained.update(state["writeback"].values())
        for row in self.documents.list():
            if row["name"].startswith("revision/") and row["name"][9:] not in retained:
                self.documents.delete(row["name"])

    def state(self):
        return self.documents.get_json("state")

    def revision(self, identifier):
        row = self.documents.get("revision/" + identifier)
        if row is None:
            raise OperationError("Stored configuration revision is unavailable.", 503)
        try:
            raw = bytes(row["content"])
            if row["media_type"] == "application/zlib":
                raw = zlib.decompress(raw)
            value = json.loads(raw)
        except (ValueError, zlib.error) as error:
            raise OperationError(
                "Stored configuration revision is corrupt.", 503
            ) from error
        result = snapshot(value["files"], value["directory"])
        if value.get("format", 1) == 1:
            # Initial document format used only file content for its hash.
            legacy = hashlib.sha256(
                json.dumps(value["files"], sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            if legacy == identifier:
                result["revision"] = identifier
        if result["revision"] != identifier:
            raise OperationError(
                "Stored configuration revision failed integrity validation.", 503
            )
        return result

    def _store_revision(self, value):
        name = "revision/" + value["revision"]
        if self.documents.get(name) is None:
            payload = {
                "format": 2,
                **{key: value[key] for key in ("files", "directory")},
            }
            self.documents.put(
                name,
                zlib.compress(json.dumps(payload, ensure_ascii=False).encode()),
                media_type="application/zlib",
                expected_revision=None,
            )

    def _state_row(self):
        row = self.documents.get("state")
        return row, json.loads(bytes(row["content"])) if row else None

    def _put_state(self, state, row):
        self.documents.put_json(
            "state", state, expected_revision=row["revision"] if row else None
        )

    def source_snapshot(self):
        try:
            current = self.source.read()
        except (OSError, UnicodeError) as error:
            raise OperationError(
                "Could not read configuration import source.", 409
            ) from error
        files = current.get("files") or [
            {"path": self.path.name, "yaml": current["yaml"]}
        ]
        value = snapshot(files, bool(current.get("directory")))
        return value, current["revision"]

    def import_source(
        self, *, seed=None, expected_revision=None, expected_source_revision=None
    ):
        with self.lock:
            row, state = self._state_row()
            if state and state.get("writeback"):
                raise OperationError(
                    "Finish write-back recovery before importing configuration.", 409
                )
            if expected_revision is not None and (
                not state or state["saved"] != expected_revision
            ):
                raise OperationError(
                    "Configuration changed. Read it again before importing.", 409
                )
            if seed is not None:
                value = snapshot(
                    [
                        {
                            "path": self.path.name,
                            "yaml": yaml.safe_dump(seed, sort_keys=False),
                        }
                    ],
                    True,
                )
                source_revision = None
            else:
                value, source_revision = self.source_snapshot()
                if (
                    expected_source_revision is not None
                    and source_revision != expected_source_revision
                ):
                    raise OperationError(
                        "Source files changed after import review.", 409
                    )
            Dashboard(value["config"], self.registry)
            self._store_revision(value)
            updated = {
                "saved": value["revision"],
                "active": value["revision"],
                "directory": value["directory"],
                "source_revision": source_revision,
                "source_document": value["revision"],
                "history_identity": (state or {}).get(
                    "history_identity",
                    type(self.source).__name__ + ":" + str(self.path.resolve()),
                ),
            }
            from backend.configuration.history import ConfigurationHistory

            self.history_identity = updated["history_identity"]
            history = ConfigurationHistory(self.documents.storage)
            if state:
                history.record(self, self.read(), "Before configuration import")
            self._put_state(updated, row)
            history.record(self, self.read(), "Imported configuration")
            self._prune()
            self.directory = value["directory"]
            self.creatable = self.writable and self.directory
            self.history_identity = updated["history_identity"]
            return value

    def active(self):
        return self.revision(self.state()["active"])

    def read(self):
        state = self.state()
        value = self.revision(state["saved"])
        return {
            **value,
            "writable": self.writable and not value["directory"],
            "editable": self.writable,
            "creatable": self.creatable and value["directory"],
            "reloadable": True,
            "managed": True,
            "active_revision": state["active"],
            "pending_activation": state["active"] != state["saved"],
            "saved_at": state.get("saved_at"),
            "write_back": self.write_back,
            "writeback_pending": bool(state.get("writeback")),
            "publishable": type(self.source) not in (FileSettings, FolderSettings)
            and self.source.writable,
            "message": "Configuration documents are stored in the database. Activate saved changes to apply them.",
        }

    def new_path(self, name, existing=False):
        return self._validated_path(name, existing, self.read())

    def _validated_path(self, name, existing, current):
        if not self.writable:
            raise OperationError("Configuration editing is disabled.", 409)
        if (
            not isinstance(name, str)
            or not name
            or len(name.encode()) > 240
            or "\\" in name
            or "\0" in name
        ):
            raise OperationError("Provide a relative YAML document path.")
        relative = Path(name)
        if (
            relative.is_absolute()
            or any(part.startswith(".") for part in relative.parts)
            or relative.suffix.lower() not in (".yaml", ".yml")
        ):
            raise OperationError("Use a visible relative .yaml/.yml document path.")
        if not existing and not current["directory"]:
            raise OperationError(
                "Adding documents requires a folder-style configuration.", 409
            )
        present = any(file["path"] == relative.as_posix() for file in current["files"])
        if present != existing:
            raise OperationError(
                "Document exists already." if present else "Document no longer exists.",
                409,
            )
        return relative

    def _proposed(self, changes, revision):
        current = self.read()
        if current["revision"] != revision:
            raise OperationError(
                "Configuration changed. Read it again before saving.", 409
            )
        replacements = {}
        for name, content, existing in changes:
            path = self._validated_path(name, existing, current).as_posix()
            if not isinstance(content, str):
                raise OperationError("Provide YAML text.")
            replacements[path] = {"path": path, "yaml": content}
        value = snapshot(
            [file for file in current["files"] if file["path"] not in replacements]
            + list(replacements.values()),
            current["directory"],
        )
        try:
            candidate = Dashboard(value["config"], self.registry)
        except (ConfigError, yaml.YAMLError) as error:
            raise OperationError(str(error)) from error
        # Only single-document sources protect these definitions from direct edits.
        if not current["directory"]:
            FileSettings.validate(
                value["yaml"],
                Dashboard(current["config"], self.registry),
                current["yaml"],
            )
        return value, candidate

    def proposed(self, name, content, revision, existing):
        return self._proposed([(name, content, existing)], revision)

    def proposed_updates(self, updates, revision):
        return self._proposed(
            [(path, content, True) for path, content in updates.items()], revision
        )

    def preview_new(self, name, content, revision, dashboard, existing=False):
        try:
            return self.proposed(name, content, revision, existing)[1]
        except (ConfigError, yaml.YAMLError) as error:
            raise OperationError(str(error)) from error

    def _commit(self, value, revision):
        row, state = self._state_row()
        if state["saved"] != revision or state.get("writeback"):
            raise OperationError(
                "Configuration changed or activation recovery is pending.", 409
            )
        from backend.configuration.history import ConfigurationHistory

        history = ConfigurationHistory(self.documents.storage)
        history.record(self, self.read(), "Before configuration edit")
        self._store_revision(value)
        if state["saved"] != value["revision"]:
            state["saved_at"] = time.time()
        state["saved"] = value["revision"]
        self._put_state(state, row)
        history.record(self, self.read(), "Saved configuration")
        self._prune()
        return {
            **self.read(),
            "message": "Configuration saved in the database. Activate configuration to apply it.",
        }

    def _save(self, name, content, revision, existing):
        with self.lock:
            value, _ = self.proposed(name, content, revision, existing)
            return {
                **self._commit(value, revision),
                "created_path": name if not existing else None,
                "saved_path": name if existing else None,
            }

    def update_documents(self, updates, revision):
        with self.lock:
            value, _ = self.proposed_updates(updates, revision)
            return self._commit(value, revision)

    def create(self, name, content, revision, dashboard):
        return self._save(name, content, revision, False)

    def update(self, name, content, revision, dashboard):
        return self._save(name, content, revision, True)

    def write(self, content, revision, dashboard):
        if self.directory:
            raise OperationError("Edit one configuration document at a time.")
        result = self._save(self.read()["files"][0]["path"], content, revision, True)
        return dashboard, result

    def activate(self, revision):
        with self.lock:
            row, state = self._state_row()
            if state["saved"] != revision:
                raise OperationError(
                    "Configuration changed. Review the saved revision again.", 409
                )
            if state.get("writeback"):
                self._recover()
                return self.active()
            if self.write_back:
                current, source_revision = self.source_snapshot()
                if source_revision != state["source_revision"]:
                    raise OperationError(
                        "Configuration files changed externally. Import or reconcile them before write-back.",
                        409,
                    )
                self._store_revision(current)
                state["writeback"] = {
                    "before": current["revision"],
                    "revision": revision,
                }
                self._put_state(state, row)
                self._recover()
            else:
                state["active"] = revision
                self._put_state(state, row)
            return self.active()

    def _recover(self):
        from backend.configuration.writeback import recover

        row, state = self._state_row()
        pending = state["writeback"]
        value = self.revision(pending["revision"])
        Dashboard(value["config"], self.registry)
        recover(self.source, self.revision(pending["before"])["files"], value["files"])
        _, source_revision = self.source_snapshot()
        state.update(
            active=pending["revision"],
            source_revision=source_revision,
            source_document=pending["revision"],
        )
        state.pop("writeback")
        self._put_state(state, row)

    def publish(self, revision, dashboard):
        if type(self.source) in (FileSettings, FolderSettings):
            raise OperationError("Use write-back for local sources.")
        state = self.state()
        if revision != state["saved"]:
            raise OperationError("Configuration changed. Review it again.", 409)
        _, result = self.source.write(
            self.read()["yaml"], state["source_revision"], dashboard
        )
        return result

    def review_import(self, revision, dashboard):
        from backend.configuration.editor import activation, difference

        if self.read()["revision"] != revision:
            raise OperationError(
                "Configuration changed. Read it again before importing.", 409
            )
        if self.state().get("writeback"):
            raise OperationError(
                "Finish write-back recovery before importing configuration.", 409
            )
        value, source_revision = self.source_snapshot()
        candidate = Dashboard(value["config"], self.registry)
        identity = json.dumps([revision, value["revision"], source_revision])
        current = self.read()
        text = lambda files: "\n".join(
            "# Document: " + f["path"] + "\n" + f["yaml"] for f in files
        )
        diff = difference(
            text(current["files"]), text(value["files"]), "Configuration documents"
        )
        return {
            "valid": True,
            "revision": revision,
            "digest": hashlib.sha256(identity.encode()).hexdigest(),
            "source_revision": source_revision,
            "source_diff": diff,
            "effective_diff": difference(
                current["yaml"], value["yaml"], "Merged configuration"
            ),
            "merged_yaml": yaml.safe_dump(value["config"], sort_keys=False),
            "warnings": activation(candidate, dashboard),
            "changed": value["revision"] != revision,
        }, candidate
