"""Shared SQLAlchemy Core persistence, defaulting to a local SQLite database."""

import atexit
import os
import threading
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import URL, create_engine, event, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import StaticPool

from backend.compatibility import setting
from backend.configuration_types import read_credential
from backend.errors import ConfigError, OperationError

_CACHE = {}
_LOCK = threading.RLock()


def legacy_files(directory):
    root = Path(directory)
    names = (
        "checks.sqlite",
        "operation-runs.sqlite",
        "configuration-history.sqlite",
        "declarack.sqlite",
        "swarmdeck.sqlite",
    )
    return (
        [
            path
            for name in names
            for path in [root / name, *root.glob("targets/*/" + name)]
            if path.is_file()
        ]
        + list(root.glob("targets/*/compose/*/source.json"))
        + list(root.glob("compose/*/source.json"))
    )


def configured_url(directory):
    value = setting("DECLARACK_DATABASE_URL")
    file = setting("DECLARACK_DATABASE_URL_FILE")
    if value and file:
        raise ConfigError(
            "Set DECLARACK_DATABASE_URL or DECLARACK_DATABASE_URL_FILE, not both."
        )
    if file:
        value = read_credential(file)
    if not value:
        return URL.create(
            "sqlite+pysqlite", database=str(Path(directory).resolve() / "state.sqlite")
        )
    return value


class Storage:
    def __init__(self, directory, url=None, *, allow_legacy=False, initialize=True):
        self.directory = Path(directory).resolve()
        try:
            self.url = make_url(url if url is not None else configured_url(directory))
            if self.url.drivername in ("postgres", "postgresql"):
                self.url = self.url.set(drivername="postgresql+psycopg")
            if self.url.get_backend_name() not in ("sqlite", "postgresql"):
                raise ConfigError(
                    "Supported database backends are SQLite and PostgreSQL."
                )
            if (
                self.url.get_backend_name() == "postgresql"
                and self.url.drivername != "postgresql+psycopg"
            ):
                raise ConfigError("Use the PostgreSQL psycopg driver.")
            options = {"pool_pre_ping": True, "hide_parameters": True}
            if (
                self.url.get_backend_name() == "postgresql"
                and "connect_timeout" not in self.url.query
            ):
                options["connect_args"] = {"connect_timeout": 10}
            if self.url.get_backend_name() == "sqlite":
                options["connect_args"] = {
                    "timeout": 15,
                    "check_same_thread": False,
                    "autocommit": False,
                }
                if self.url.database in (None, "", ":memory:"):
                    options["poolclass"] = StaticPool
                else:
                    path = Path(self.url.database)
                    if not path.is_absolute():
                        raise ConfigError("Use an absolute path for a SQLite database.")
                    if (
                        not path.exists()
                        and not allow_legacy
                        and legacy_files(directory)
                    ):
                        raise OperationError(
                            "Legacy storage found. Stop the controller and run python -m backend.storage import-legacy --source /data before starting.",
                            409,
                        )
                    if not initialize and not path.is_file():
                        raise OperationError("Source database does not exist.")
                    if initialize:
                        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.engine = create_engine(self.url, **options)
            if self.url.get_backend_name() == "sqlite":

                @event.listens_for(self.engine, "connect")
                def configure(connection, record):
                    connection.autocommit = True
                    connection.execute("PRAGMA foreign_keys=ON")
                    connection.autocommit = False

            if initialize:
                self.migrate()
            else:
                config = Config()
                config.set_main_option(
                    "script_location", str(Path(__file__).parent / "migrations")
                )
                with self.engine.connect() as connection:
                    if (
                        MigrationContext.configure(connection).get_current_revision()
                        != ScriptDirectory.from_config(config).get_current_head()
                    ):
                        raise OperationError(
                            "Source schema is not current. Upgrade it explicitly before transferring."
                        )
            if not allow_legacy and legacy_files(directory):
                from backend.storage.schema import documents

                with self.engine.connect() as connection:
                    imported = connection.execute(
                        select(documents.c.name).where(
                            documents.c.namespace == "framework.storage",
                            documents.c.name == "legacy-import",
                        )
                    ).first()
                if not imported:
                    raise OperationError(
                        "Legacy storage found. Stop the controller and run python -m backend.storage import-legacy --source /data before starting.",
                        409,
                    )
            if (
                initialize
                and self.url.get_backend_name() == "sqlite"
                and self.url.database
                not in (
                    None,
                    "",
                    ":memory:",
                )
            ):
                os.chmod(self.url.database, 0o600)
        except OperationError:
            if hasattr(self, "engine"):
                self.engine.dispose()
            raise
        except (SQLAlchemyError, ValueError, OSError, ImportError) as error:
            if hasattr(self, "engine"):
                self.engine.dispose()
            raise OperationError(
                "Could not initialize database storage. Check the database URL, credentials, driver and connectivity.",
                503,
            ) from error

    def migrate(self):
        config = Config()
        config.set_main_option(
            "script_location", str(Path(__file__).parent / "migrations")
        )
        with self.engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    @contextmanager
    def transaction(self):
        """Acquire SQLite's writer reservation before reads can become stale."""
        with self.engine.connect() as connection, connection.begin():
            if self.url.get_backend_name() == "sqlite":
                # Python's autocommit=False opens a fresh deferred transaction.
                # No statements have run on this new connection yet; replace it
                # with IMMEDIATE so concurrent writers wait rather than fail
                # while upgrading a read snapshot to a write transaction.
                connection.exec_driver_sql("ROLLBACK")
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            yield connection

    def documents(self, namespace, scope="__default__"):
        from backend.storage.documents import Documents

        return Documents(self, namespace, scope)


def get_storage(directory):
    if isinstance(directory, Storage):
        return directory
    key = str(Path(directory).resolve())
    with _LOCK:
        if key not in _CACHE:
            _CACHE[key] = Storage(directory)
        return _CACHE[key]


def close_storages():
    with _LOCK:
        for storage in _CACHE.values():
            storage.engine.dispose()
        _CACHE.clear()


atexit.register(close_storages)
