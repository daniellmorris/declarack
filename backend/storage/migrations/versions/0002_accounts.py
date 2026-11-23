"""Installation administrators, opaque sessions and shared login throttling."""

from alembic import op
from sqlalchemy import Column, Float, Integer, String, Text

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "auth_control",
        Column("id", Integer, primary_key=True),
        Column("version", Integer, nullable=False),
    )
    op.create_table(
        "users",
        Column("id", String(32), primary_key=True),
        Column("username", String(64), nullable=False, unique=True),
        Column("password_hash", Text, nullable=False),
        Column("disabled", Integer, nullable=False, server_default="0"),
        Column("created", Float, nullable=False),
        Column("last_login", Float),
    )
    op.create_table(
        "user_sessions",
        Column("token_hash", String(64), primary_key=True),
        Column("user_id", String(32), nullable=False),
        Column("created", Float, nullable=False),
        Column("expires", Float, nullable=False),
    )
    op.create_index("user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_table(
        "login_limits",
        Column("key", String(64), primary_key=True),
        Column("failures", Integer, nullable=False),
        Column("expires", Float, nullable=False),
    )


def downgrade():
    for name in ("login_limits", "user_sessions", "users", "auth_control"):
        op.drop_table(name)
