"""Recognize revisions applied with the earlier study SQL scripts."""

from alembic import op
from sqlalchemy import inspect


def revision_present(columns: dict[str, set[str]]) -> bool:
    inspector = inspect(op.get_bind())
    present: set[tuple[str, str]] = set()
    expected = {(table, name) for table, names in columns.items() for name in names}
    for table in columns:
        if not inspector.has_table(table):
            raise RuntimeError(f"Restore the project database before upgrading. Missing {table}.")
        present.update((table, column["name"]) for column in inspector.get_columns(table))
    found = expected & present
    if found and found != expected:
        missing = ", ".join(f"{table}.{name}" for table, name in sorted(expected - found))
        raise RuntimeError(f"Incomplete study schema revision. Missing {missing}.")
    return found == expected
