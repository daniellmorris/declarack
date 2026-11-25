"""Bounded configuration source snapshots in the shared persistence service."""

import hashlib
import json
import time
from uuid import uuid4

from sqlalchemy import delete, insert, select

from backend.errors import OperationError
from backend.storage import get_storage
from backend.storage.schema import snapshots


class ConfigurationHistory:
    def __init__(self, directory, limit=20):
        self.storage = get_storage(directory)
        self.limit = limit

    @staticmethod
    def source(settings):
        return hashlib.sha256(
            getattr(settings, "history_identity", type(settings).__name__ + ":" + str(settings.path.resolve())).encode()
        ).hexdigest()

    @staticmethod
    def files(settings, snapshot):
        return snapshot.get("files") or [
            {"path": settings.path.name, "yaml": snapshot["yaml"]}
        ]

    def record(self, settings, snapshot, reason):
        source = self.source(settings)
        with self.storage.transaction() as db:
            latest = db.execute(
                select(snapshots.c.revision)
                .where(snapshots.c.source == source)
                .order_by(snapshots.c.created.desc())
                .limit(1)
            ).scalar()
            if latest == snapshot["revision"]:
                return
            db.execute(
                insert(snapshots).values(
                    id=uuid4().hex,
                    source=source,
                    revision=snapshot["revision"],
                    created=time.time(),
                    reason=reason,
                    files=json.dumps(self.files(settings, snapshot)),
                )
            )
            retained = (
                select(snapshots.c.id)
                .where(snapshots.c.source == source)
                .order_by(snapshots.c.created.desc())
                .limit(self.limit)
            )
            db.execute(
                delete(snapshots).where(
                    snapshots.c.source == source, snapshots.c.id.not_in(retained)
                )
            )

    def list(self, settings):
        with self.storage.engine.connect() as db:
            rows = (
                db.execute(
                    select(snapshots)
                    .where(snapshots.c.source == self.source(settings))
                    .order_by(snapshots.c.created.desc())
                )
                .mappings()
                .all()
            )
        return [
            {
                "id": r["id"],
                "revision": r["revision"],
                "created": r["created"],
                "reason": r["reason"],
                "paths": [f["path"] for f in json.loads(r["files"])],
            }
            for r in rows
        ]

    def draft(self, settings, snapshot_id, path):
        with self.storage.engine.connect() as db:
            content = db.execute(
                select(snapshots.c.files).where(
                    snapshots.c.source == self.source(settings),
                    snapshots.c.id == snapshot_id,
                )
            ).scalar()
        if content is None:
            raise OperationError("Configuration revision not found.", 404)
        file = next((f for f in json.loads(content) if f["path"] == path), None)
        if file is None:
            raise OperationError("This file is not present in that revision.", 404)
        return {
            "path": path,
            "yaml": file["yaml"],
            "message": "Historical content loaded as a draft. Review and save it before reloading.",
        }

    def compare(self, settings, snapshot_id, path):
        from backend.configuration.editor import difference

        historical = self.draft(settings, snapshot_id, path)
        current = settings.read()
        file = next((f for f in self.files(settings, current) if f["path"] == path), None)
        before = file["yaml"] if file else ""
        diff = difference(before, historical["yaml"], path)
        diff["text"] = diff["text"].replace(path + " (draft)", path + " (selected revision)", 1)
        return {"path": path, "current_revision": current["revision"],
                "changed": before != historical["yaml"], "diff": diff}
