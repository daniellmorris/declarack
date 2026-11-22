"""Explicit, transactional state import and backend transfer; never erase sources."""

import base64
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import func, insert, select, text

from backend.compatibility import database_path
from backend.errors import OperationError
from backend.storage.schema import (
    check_history,
    checks,
    metadata,
    runs,
    snapshots,
)


def empty(connection):
    if any(
        connection.execute(select(func.count()).select_from(table)).scalar()
        for table in metadata.sorted_tables
    ):
        raise OperationError(
            "Destination storage is not empty. Use a new database; existing data is never overwritten.",
            409,
        )


def reset_sequence(connection):
    if connection.dialect.name == "postgresql":
        connection.execute(
            text(
                "SELECT setval(pg_get_serial_sequence('check_history','sequence'), COALESCE((SELECT MAX(sequence) FROM check_history),0)+1, false)"
            )
        )


def legacy_rows(path, table):
    if not path.is_file():
        return []
    # Only read known tables from operator-selected legacy files, without modifying them.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if not db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone():
            return []
        return [dict(row) for row in db.execute('SELECT * FROM "' + table + '"')]


def import_legacy(storage, directory):
    root = Path(directory).resolve()
    from backend.storage import legacy_files

    if not root.is_dir() or not legacy_files(root):
        raise OperationError(
            "No recognized legacy stores found in the selected source directory."
        )
    counts = {}
    with storage.engine.begin() as connection:
        empty(connection)
        for filename, old, table in [
            ("checks.sqlite", "checks", checks),
            ("checks.sqlite", "check_history", check_history),
            ("operation-runs.sqlite", "runs", runs),
            ("configuration-history.sqlite", "snapshots", snapshots),
        ]:
            rows = legacy_rows(root / filename, old)
            if rows:
                connection.execute(insert(table), rows)
            counts[table.name] = len(rows)
        locations = [
            ("__default__", root),
            *(
                (path.name, path)
                for path in (root / "targets").glob("*")
                if path.is_dir()
            ),
        ]
        for scope, path in locations:
            records = storage.documents("swarm.stacks", scope)
            rows = legacy_rows(database_path(path), "stacks")
            key = path / "credential.key"
            cipher = None
            if key.is_file():
                try:
                    cipher = Fernet(key.read_bytes())
                except ValueError as error:
                    raise OperationError(
                        "The legacy credential key is invalid. Restore the matching key before importing."
                    ) from error
                storage.documents("swarm.credentials", scope).put(
                    "encryption-key", key.read_bytes(), connection=connection
                )
            for row in rows:
                if row["token"]:
                    if cipher is None:
                        raise OperationError(
                            "Legacy encrypted credentials require credential.key. Restore the matching key before importing."
                        )
                    try:
                        cipher.decrypt(row["token"])
                    except InvalidToken as error:
                        raise OperationError(
                            "Legacy credentials do not match credential.key. Restore the matching key before importing."
                        ) from error
                records.put_json(
                    row["name"],
                    {
                        "source": json.loads(row["source"]),
                        "token": base64.b64encode(row["token"]).decode()
                        if row["token"]
                        else None,
                        "deployed": row["deployed"],
                        "commit": row["commit_sha"],
                    },
                    connection=connection,
                )
                counts["stacks"] = counts.get("stacks", 0) + 1
            for source in (path / "compose").glob("*/source.json"):
                value = json.loads(source.read_text())
                if value.get("type") == "inline":
                    value["yaml"] = (source.parent / "compose.yaml").read_text()
                storage.documents("docker.compose", scope).put_json(
                    source.parent.name, value, connection=connection
                )
                counts["compose"] = counts.get("compose", 0) + 1
        storage.documents("framework.storage").put_json(
            "legacy-import",
            {"source": str(root), "completed": time.time(), "counts": counts},
            connection=connection,
        )
        reset_sequence(connection)
    return counts


def transfer(source, destination):
    if source.url == destination.url:
        raise OperationError("Source and destination databases must differ.")
    counts = {}
    with source.engine.connect() as incoming, destination.engine.begin() as outgoing:
        incoming = incoming.execution_options(isolation_level="SERIALIZABLE")
        with incoming.begin():
            empty(outgoing)
            for table in metadata.sorted_tables:
                count = 0
                batch = []
                for row in incoming.execute(select(table)).mappings():
                    batch.append(dict(row))
                    count += 1
                    if len(batch) >= 250:
                        outgoing.execute(insert(table), batch)
                        batch = []
                if batch:
                    outgoing.execute(insert(table), batch)
                counts[table.name] = count
            reset_sequence(outgoing)
    return counts
