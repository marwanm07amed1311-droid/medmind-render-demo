"""Make the SQL Server schema work on SQLite.

The models import mssql dialect types directly (UNIQUEIDENTIFIER, DATETIMEOFFSET, ...) and many
tables rely on T-SQL server defaults (NEWID(), SYSDATETIMEOFFSET(), GETUTCDATE()) plus CHECK
constraints written in T-SQL. SQLite understands none of that.

Importing this module registers SQLite renderings for the types, then `prepare_metadata()` swaps
every T-SQL server default for an equivalent Python-side default and drops the T-SQL CHECK
constraints. Base.metadata.create_all() then builds the same schema on a SQLite file.

This file is additive: nothing under app/ is modified. Only server.py imports it.
"""
import datetime
import uuid

from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects import mssql

RENDERINGS = {
    "UNIQUEIDENTIFIER": "CHAR(36)",
    "DATETIMEOFFSET": "DATETIME",
    "DATETIME2": "DATETIME",
    "SMALLDATETIME": "DATETIME",
    "MONEY": "NUMERIC(19, 4)",
    "SMALLMONEY": "NUMERIC(10, 4)",
    "BIT": "BOOLEAN",
    "TINYINT": "INTEGER",
    "NVARCHAR": "VARCHAR",
    "NCHAR": "CHAR",
    "NTEXT": "TEXT",
    "IMAGE": "BLOB",
    "VARBINARY": "BLOB",
    "BINARY": "BLOB",
    "ROWVERSION": "BLOB",
    "TIMESTAMP": "BLOB",
    "XML": "TEXT",
    "SQL_VARIANT": "TEXT",
}


def _render(type_name):
    def render(type_, compiler, **kw):
        return RENDERINGS[type_name]

    return render


for _name in RENDERINGS:
    _type = getattr(mssql, _name, None)
    if _type is not None:
        compiles(_type, "sqlite")(_render(_name))


def _python_default_for(text):
    """Map a T-SQL default expression to a Python callable."""
    lowered = (text or "").lower()
    if "newid" in lowered:
        return uuid.uuid4
    if any(token in lowered for token in ("sysdatetime", "getdate", "sysutcdatetime", "current_timestamp")):
        return datetime.datetime.utcnow
    return None


def prepare_metadata(metadata):
    """Swap T-SQL server defaults for Python defaults and drop T-SQL CHECK constraints."""
    from sqlalchemy import CheckConstraint
    from sqlalchemy.schema import ColumnDefault

    for table in metadata.tables.values():
        for column in table.columns:
            if column.server_default is not None:
                raw = getattr(column.server_default, "arg", None)
                text = str(raw) if raw is not None else ""
                column.server_default = None
                replacement = _python_default_for(text)
                if replacement is not None and column.default is None:
                    column.default = ColumnDefault(replacement)

        for constraint in list(table.constraints):
            if isinstance(constraint, CheckConstraint):
                table.constraints.discard(constraint)
        for column in table.columns:
            for constraint in list(column.constraints):
                if isinstance(constraint, CheckConstraint):
                    column.constraints.discard(constraint)


# Older name kept so the deployment scripts read clearly.
strip_server_defaults = prepare_metadata


def strip_tsql_constraints(metadata):
    """Kept for callers that only want the CHECK constraints removed."""
    from sqlalchemy import CheckConstraint

    for table in metadata.tables.values():
        for constraint in list(table.constraints):
            if isinstance(constraint, CheckConstraint):
                table.constraints.discard(constraint)
        for column in table.columns:
            for constraint in list(column.constraints):
                if isinstance(constraint, CheckConstraint):
                    column.constraints.discard(constraint)
