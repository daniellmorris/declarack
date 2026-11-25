"""Non-blocking cross-process coordination for multi-transaction workflows."""

import fcntl
import hashlib
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import text

from backend.errors import OperationError


@contextmanager
def advisory_lock(storage, name):
    digest = hashlib.sha256(name.encode()).digest()
    if storage.url.get_backend_name() == "postgresql":
        key = int.from_bytes(digest[:8], "big", signed=True)
        with storage.engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as db:
            if not db.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": key}
            ).scalar():
                raise OperationError(
                    "Another permission change is in progress. Try again.", 409
                )
            try:
                yield
            finally:
                db.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
    else:
        database = storage.url.database
        root = (
            Path(database).parent
            if database and database != ":memory:"
            else storage.directory
        )
        root.mkdir(parents=True, exist_ok=True)
        filename = (
            (Path(database).name if database else "memory")
            + "."
            + digest.hex()[:16]
            + ".lock"
        )
        with (root / filename).open("a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise OperationError(
                    "Another permission change is in progress. Try again.", 409
                ) from error
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
