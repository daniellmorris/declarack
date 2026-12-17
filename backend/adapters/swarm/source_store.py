"""Swarm-owned source records on the framework's versioned document service."""

import base64
import json

from cryptography.fernet import Fernet

from backend.errors import OperationError
from backend.sources.git import source_identity
from backend.storage.documents import scope_key


class StackSources:
    def __init__(self, storage, target=None):
        self.sources = storage.documents("swarm.stacks", scope_key(target))
        self.credentials = storage.documents("swarm.credentials", scope_key(target))

    def cipher(self):
        row = self.credentials.get("encryption-key")
        if row is None:
            try:
                self.credentials.put(
                    "encryption-key", Fernet.generate_key(), expected_revision=None
                )
            except OperationError as error:
                if error.status != 409:
                    raise
            row = self.credentials.get("encryption-key")
        return Fernet(bytes(row["content"]))

    def records(self, name=None):
        if name is not None:
            value = self.sources.get_json(name)
            return (
                (
                    json.dumps(value["source"]),
                    base64.b64decode(value["token"]) if value.get("token") else None,
                )
                if value
                else None
            )
        return [
            (
                row["name"],
                json.dumps(value["source"]),
                value.get("deployed"),
                value.get("commit"),
                bool(value.get("token")),
            )
            for row in self.sources.list()
            for value in [json.loads(bytes(row["content"]))]
        ]

    def save(self, name, source, token):
        current = self.sources.get_json(name) or {}
        reset = (
            {"commit": None}
            if source_identity(current.get("source", {})) != source_identity(source)
            else {}
        )
        self.patch(
            name,
            {
                **reset,
                "source": source,
                "token": base64.b64encode(token).decode() if token else None,
            },
        )

    def deployed(self, name, commit):
        from datetime import datetime, timezone

        self.patch(
            name,
            {
                "commit": commit,
                "deployed": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )

    def patch(self, name, changes):
        for _ in range(3):
            row = self.sources.get(name)
            value = json.loads(bytes(row["content"])) if row else {}
            try:
                self.sources.put_json(
                    name,
                    {**value, **changes},
                    expected_revision=row["revision"] if row else None,
                )
                return
            except OperationError as error:
                if error.status != 409:
                    raise
        raise OperationError(
            "The saved stack changed concurrently. Read it again.", 409
        )
