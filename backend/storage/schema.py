"""Current framework tables. Migration revisions retain their own schema snapshots."""

from sqlalchemy import (
    Column,
    Float,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
)

metadata = MetaData()
documents = Table(
    "documents",
    metadata,
    Column("namespace", String(128), primary_key=True),
    Column("scope", String(128), primary_key=True),
    Column("name", String(512), primary_key=True),
    Column("content", LargeBinary, nullable=False),
    Column("media_type", String(128), nullable=False),
    Column("revision", String(64), nullable=False),
    Column("updated", Float, nullable=False),
)
snapshots = Table(
    "configuration_snapshots",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("source", String(64), nullable=False),
    Column("revision", String(128)),
    Column("created", Float),
    Column("reason", Text),
    Column("files", Text),
)
Index("configuration_snapshots_source_created", snapshots.c.source, snapshots.c.created)
checks = Table(
    "checks",
    metadata,
    Column("id", String(128), primary_key=True),
    Column("revision", String(64)),
    Column("state", String(32)),
    Column("paused", Integer, nullable=False, server_default="0"),
    Column("failures", Integer, nullable=False, server_default="0"),
    Column("successes", Integer, nullable=False, server_default="0"),
    Column("checked", Float),
    Column("last_success", Float),
    Column("next_run", Float, nullable=False, server_default="0"),
    Column("message", Text),
)
check_history = Table(
    "check_history",
    metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("id", String(128)),
    Column("checked", Float),
    Column("ok", Integer),
    Column("state", String(32)),
    Column("transition", Integer),
    Column("message", Text),
    Column("duration_ms", Integer),
)
Index("check_history_id", check_history.c.id, check_history.c.sequence)
runs = Table(
    "operation_runs",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("target", String(128)),
    Column("resource", Text),
    Column("status", String(32)),
    Column("started", Float),
    Column("finished", Float),
    Column("metadata", Text),
    Column("steps", Text),
    Column("recovery", Text),
    Column("result", Text),
    Column("error", Text),
)

# Installation accounts are separate from target credentials/configuration documents.
auth_control = Table(
    "auth_control",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("version", Integer, nullable=False),
)
users = Table(
    "users",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("username", String(64), nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("disabled", Integer, nullable=False, server_default="0"),
    Column("created", Float, nullable=False),
    Column("last_login", Float),
)
sessions = Table(
    "user_sessions",
    metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", String(32), nullable=False),
    Column("created", Float, nullable=False),
    Column("expires", Float, nullable=False),
)
Index("user_sessions_user_id", sessions.c.user_id)
login_limits = Table(
    "login_limits",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("failures", Integer, nullable=False),
    Column("expires", Float, nullable=False),
)

notifications = Table(
    "notifications",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("destination", String(80), nullable=False),
    Column("revision", String(64), nullable=False),
    Column("check_id", String(80)),
    Column("event", String(16), nullable=False),
    Column("title", Text, nullable=False),
    Column("body", Text, nullable=False),
    Column("status", String(16), nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("created", Float, nullable=False),
    Column("next_run", Float, nullable=False),
    Column("finished", Float),
    Column("message", Text, nullable=False),
)
Index("notifications_due", notifications.c.status, notifications.c.next_run)
