from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from atlas.config import Settings
from atlas.models import ColumnInfo, ForeignKeyInfo, SchemaInfo, TableInfo


def discover_schema(engine: Engine, settings: Settings) -> SchemaInfo:
    inspector = inspect(engine)
    visible = set(inspector.get_table_names(schema=settings.allowed_schema))
    tables = []
    for name in settings.allowed_tables:
        if name not in visible:
            continue
        columns = [
            ColumnInfo(
                name=col["name"],
                type=str(col["type"]),
                nullable=bool(col["nullable"]),
                comment=col.get("comment"),
            )
            for col in inspector.get_columns(name, schema=settings.allowed_schema)
        ]
        foreign_keys = []
        for fk in inspector.get_foreign_keys(name, schema=settings.allowed_schema):
            if fk.get("referred_schema") not in (None, settings.allowed_schema):
                continue
            if fk["referred_table"] not in settings.allowed_tables:
                continue
            foreign_keys.append(ForeignKeyInfo(
                columns=fk["constrained_columns"],
                referred_table=fk["referred_table"],
                referred_columns=fk["referred_columns"],
            ))
        comment = inspector.get_table_comment(name, schema=settings.allowed_schema).get("text")
        pk = inspector.get_pk_constraint(name, schema=settings.allowed_schema).get("constrained_columns") or []
        tables.append(TableInfo(name=name, comment=comment, columns=columns, primary_key=pk, foreign_keys=foreign_keys))
    return SchemaInfo(schema_name=settings.allowed_schema, tables=tables)
