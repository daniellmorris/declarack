"""Small versioned documents/artifacts shared by adapters and framework stores."""

import hashlib
import json
import re
import time

from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from backend.errors import OperationError
from backend.storage.schema import documents

UNSET = object()
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024


def scope_key(target=None):
    return (target or {}).get("_storage") or "__default__"


class Documents:
    def __init__(self, storage, namespace, scope="__default__"):
        for value in (namespace, scope):
            if (
                not isinstance(value, str)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value)
                or value in (".", "..")
            ):
                raise OperationError("Invalid storage namespace or scope.")
        self.storage, self.namespace, self.scope = storage, namespace, scope

    def where(self, name=None):
        conditions = [
            documents.c.namespace == self.namespace,
            documents.c.scope == self.scope,
        ]
        if name is not None:
            if (
                not isinstance(name, str)
                or not name
                or len(name.encode()) > 512
                or "\0" in name
            ):
                raise OperationError("Invalid document name.")
            conditions.append(documents.c.name == name)
        return conditions

    def get(self, name, connection=None):
        statement = select(documents).where(*self.where(name))
        if connection is not None:
            return connection.execute(statement).mappings().first()
        with self.storage.engine.connect() as db:
            return db.execute(statement).mappings().first()

    def list(self):
        with self.storage.engine.connect() as db:
            return (
                db.execute(
                    select(documents).where(*self.where()).order_by(documents.c.name)
                )
                .mappings()
                .all()
            )

    def put(
        self,
        name,
        content,
        media_type="application/octet-stream",
        expected_revision=UNSET,
        connection=None,
    ):
        if not isinstance(content, bytes) or len(content) > MAX_DOCUMENT_BYTES:
            raise OperationError("Documents must be bytes under 2 MiB.")
        values = {
            "content": content,
            "media_type": media_type,
            "revision": hashlib.sha256(content).hexdigest(),
            "updated": time.time(),
        }

        def write(db):
            previous = self.get(name, db)
            if (
                expected_revision is not UNSET
                and (previous["revision"] if previous else None) != expected_revision
            ):
                raise OperationError(
                    "The stored document changed. Read it again before saving.", 409
                )
            if previous:
                result = db.execute(
                    update(documents)
                    .where(
                        *self.where(name), documents.c.revision == previous["revision"]
                    )
                    .values(**values)
                )
                if result.rowcount != 1:
                    raise OperationError(
                        "The stored document changed during saving.", 409
                    )
            else:
                db.execute(
                    insert(documents).values(
                        namespace=self.namespace, scope=self.scope, name=name, **values
                    )
                )
            return values["revision"]

        try:
            if connection is not None:
                return write(connection)
            with self.storage.engine.begin() as db:
                return write(db)
        except IntegrityError as error:
            raise OperationError(
                "The stored document changed during saving.", 409
            ) from error

    def put_json(self, name, value, **options):
        return self.put(
            name,
            json.dumps(value, allow_nan=False).encode(),
            media_type="application/json",
            **options,
        )

    def get_json(self, name, default=None):
        row = self.get(name)
        return json.loads(bytes(row["content"])) if row else default

    def delete(self, name, expected_revision=UNSET):
        with self.storage.engine.begin() as db:
            previous = self.get(name, db)
            if (
                expected_revision is not UNSET
                and (previous["revision"] if previous else None) != expected_revision
            ):
                raise OperationError("The stored document changed.", 409)
            db.execute(delete(documents).where(*self.where(name)))
