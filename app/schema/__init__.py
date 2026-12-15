"""Apply the schema history to an existing PostgreSQL installation."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import Connection


def upgrade_schema(connection: Connection) -> None:
    """Run inside the caller's transaction and serialize competing upgrades."""
    if connection.dialect.name != "postgresql" or not connection.in_transaction():
        raise ValueError("A PostgreSQL transaction is required to upgrade the schema.")
    connection.execute(text("SELECT pg_advisory_xact_lock(168531209, 1)"))
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")
