"""Embedded Alembic environment; the host provides the transaction connection."""

from alembic import context

from backend.storage.schema import metadata

context.configure(
    connection=context.config.attributes["connection"],
    target_metadata=metadata,
    render_as_batch=True,
)
with context.begin_transaction():
    context.run_migrations()
