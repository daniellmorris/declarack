"""Initial portable state schema."""

from alembic import op
from sqlalchemy import Column, Float, Integer, LargeBinary, String, Text

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "documents",
        Column("namespace", String(128), primary_key=True),
        Column("scope", String(128), primary_key=True),
        Column("name", String(512), primary_key=True),
        Column("content", LargeBinary, nullable=False),
        Column("media_type", String(128), nullable=False),
        Column("revision", String(64), nullable=False),
        Column("updated", Float, nullable=False),
    )
    op.create_table(
        "configuration_snapshots",
        Column("id", String(32), primary_key=True),
        Column("source", String(64), nullable=False),
        Column("revision", String(128)),
        Column("created", Float),
        Column("reason", Text),
        Column("files", Text),
    )
    op.create_index(
        "configuration_snapshots_source_created",
        "configuration_snapshots",
        ["source", "created"],
    )
    op.create_table(
        "checks",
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
    op.create_table(
        "check_history",
        Column("sequence", Integer, primary_key=True, autoincrement=True),
        Column("id", String(128)),
        Column("checked", Float),
        Column("ok", Integer),
        Column("state", String(32)),
        Column("transition", Integer),
        Column("message", Text),
        Column("duration_ms", Integer),
    )
    op.create_index("check_history_id", "check_history", ["id", "sequence"])
    op.create_table(
        "operation_runs",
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


def downgrade():
    for name in (
        "operation_runs",
        "check_history",
        "checks",
        "configuration_snapshots",
        "documents",
    ):
        op.drop_table(name)
