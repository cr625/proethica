"""Use the transaction opened by the upgrade-schema command."""

from alembic import context

context.configure(
    connection=context.config.attributes["connection"],
    version_table="proethica_schema_version",
)
with context.begin_transaction():
    context.run_migrations()
