"""Persistent bounded notification outbox and delivery history."""

from alembic import op
from sqlalchemy import Column, Float, Integer, String, Text

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notifications",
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
    op.create_index("notifications_due", "notifications", ["status", "next_run"])


def downgrade():
    op.drop_table("notifications")
