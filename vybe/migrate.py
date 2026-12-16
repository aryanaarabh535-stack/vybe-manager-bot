"""
Lightweight schema migration.

This project does not use a full Alembic setup (overkill for a single-file
SQLite deployment), but upgrading Vybe Manager can still add new columns to
tables that already exist on disk. `init_db()` (Base.metadata.create_all)
only creates missing *tables*, it never alters an existing one — so a column
added to a model after someone's DB was already created would silently be
ignored and every INSERT into that table would fail.

`run_migrations()` closes that gap: for every mapped table, it compares the
model's columns against what's actually in the database and ALTERs the table
to add anything missing, using the column's default where the model defines
one. It's additive-only (it never drops or renames a column), which is all
that's needed for every change made to models.py so far.

Call it once at startup, right after init_db().
"""
from __future__ import annotations

from sqlalchemy import inspect, text

from vybe.models import Base


def _sqlite_type_for(column) -> str:
    python_type = column.type.python_type
    if python_type is int:
        return "INTEGER"
    if python_type is float:
        return "REAL"
    if python_type is bool:
        return "BOOLEAN"
    return "TEXT"  # covers str, datetime (stored as ISO text by SQLAlchemy on sqlite)


def run_migrations(engine) -> list[str]:
    """Returns a list of human-readable descriptions of columns it added."""
    added = []
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue  # brand-new table — create_all already handled it
            existing_columns = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing_columns:
                    continue
                col_type = _sqlite_type_for(column)
                default_clause = ""
                if column.default is not None and column.default.is_scalar:
                    value = column.default.arg
                    if isinstance(value, bool):
                        default_clause = f" DEFAULT {1 if value else 0}"
                    elif isinstance(value, (int, float)):
                        default_clause = f" DEFAULT {value}"
                    elif isinstance(value, str):
                        escaped = value.replace("'", "''")
                        default_clause = f" DEFAULT '{escaped}'"
                conn.execute(text(
                    f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}{default_clause}'
                ))
                added.append(f"{table.name}.{column.name}")
    return added
