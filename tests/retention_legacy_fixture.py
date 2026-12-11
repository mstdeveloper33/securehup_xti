"""Rebuild empty P08 retention tables in a frozen legacy layout."""

from xti.adapters.data_retention_schema import TABLES, V97_DDL, V101_DDL, V102_DDL


def _rebuild(connection, ddl):
    existing = {
        table for table in TABLES if connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (table,),
        ).fetchone()
    }
    if not existing:
        return
    if existing != set(TABLES):
        raise ValueError("Fixture contains a partial P08 retention layout")
    for table in TABLES:
        if connection.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            raise ValueError("Fixture contains P08 retention evidence")
    for table in reversed(tuple(TABLES)):
        connection.execute("DROP TABLE " + table)
    for statement in ddl:
        connection.execute(statement)


def retention_layout_v97(connection):
    _rebuild(connection, V97_DDL)


def retention_layout_v101(connection):
    _rebuild(connection, V101_DDL)


def retention_layout_v102(connection):
    _rebuild(connection, V102_DDL)
